"""All four stores in one SQLite file. Safe to share between threads and processes."""

import sqlite3
import time
from collections.abc import Callable, Generator
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sf_core.artifacts import ArtifactContent, artifact_adapter
from sf_core.base import new_id, now
from sf_core.enums import Stage
from sf_core.gates import Decision, FeedbackRecord
from sf_core.work import StageRun, WorkItem
from sf_core_sdk.interfaces import AlreadyExists, Conflict, Lease, NotFound

BUSY_TIMEOUT_SECONDS = 30

# `seq` remembers the order rows were first stored in. `body` is the whole record as JSON.
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS work_items (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT NOT NULL, id TEXT NOT NULL,
        project_id TEXT NOT NULL, created_us INTEGER NOT NULL, body TEXT NOT NULL,
        UNIQUE (org_id, id))""",
    """CREATE INDEX IF NOT EXISTS work_items_by_project
        ON work_items (org_id, project_id, created_us)""",
    """CREATE TABLE IF NOT EXISTS stage_runs (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT NOT NULL, work_item_id TEXT NOT NULL,
        id TEXT NOT NULL, body TEXT NOT NULL, UNIQUE (org_id, work_item_id, id))""",
    """CREATE TABLE IF NOT EXISTS decisions (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT NOT NULL, work_item_id TEXT NOT NULL,
        id TEXT NOT NULL, body TEXT NOT NULL, UNIQUE (org_id, id))""",
    "CREATE INDEX IF NOT EXISTS decisions_by_item ON decisions (org_id, work_item_id)",
    """CREATE TABLE IF NOT EXISTS ledger (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT NOT NULL, work_item_id TEXT NOT NULL,
        id TEXT NOT NULL, created_us INTEGER NOT NULL, body TEXT NOT NULL, UNIQUE (org_id, id))""",
    "CREATE INDEX IF NOT EXISTS ledger_by_item ON ledger (org_id, work_item_id, created_us)",
    """CREATE TRIGGER IF NOT EXISTS ledger_no_update BEFORE UPDATE ON ledger
        BEGIN SELECT RAISE(ABORT, 'the ledger is append-only'); END""",
    """CREATE TRIGGER IF NOT EXISTS ledger_no_delete BEFORE DELETE ON ledger
        BEGIN SELECT RAISE(ABORT, 'the ledger is append-only'); END""",
    # INSERT OR REPLACE removes the old row without running the delete trigger.
    """CREATE TRIGGER IF NOT EXISTS ledger_no_replace BEFORE INSERT ON ledger
        WHEN EXISTS (SELECT 1 FROM ledger
            WHERE (org_id = NEW.org_id AND id = NEW.id) OR seq = NEW.seq)
        BEGIN SELECT RAISE(ABORT, 'the ledger is append-only'); END""",
    """CREATE TABLE IF NOT EXISTS artifacts (
        org_id TEXT NOT NULL, work_item_id TEXT NOT NULL, stage TEXT NOT NULL,
        version INTEGER NOT NULL, ref TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY (org_id, work_item_id, stage, version), UNIQUE (org_id, ref))""",
    """CREATE TABLE IF NOT EXISTS locks (
        name TEXT PRIMARY KEY, owner TEXT NOT NULL, token TEXT NOT NULL,
        expires_us INTEGER NOT NULL)""",
)

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _micros(moment: datetime) -> int:
    return (moment.astimezone(UTC) - _EPOCH) // timedelta(microseconds=1)


class SqliteStore:
    """Implements RecordStore, LedgerStore, ArtifactStore and LockStore."""

    def __init__(self, path: Path, clock: Callable[[], datetime] = now) -> None:
        self._path = path
        self._clock = clock
        path.parent.mkdir(parents=True, exist_ok=True)
        self._use_wal()
        with self._transaction() as db:
            for statement in SCHEMA:
                db.execute(statement)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, timeout=BUSY_TIMEOUT_SECONDS, isolation_level=None)

    def _use_wal(self) -> None:
        """Retries, because SQLite ignores the busy timeout while it switches to WAL."""
        deadline = time.monotonic() + BUSY_TIMEOUT_SECONDS
        while True:
            try:
                with closing(self._connect()) as db:
                    db.execute("PRAGMA journal_mode = WAL")
                return
            except sqlite3.OperationalError as error:
                if error.sqlite_errorcode != sqlite3.SQLITE_BUSY or time.monotonic() > deadline:
                    raise
                time.sleep(0.01)

    @contextmanager
    def _transaction(self) -> Generator[sqlite3.Connection]:
        """One write at a time. Commits at the end, or rolls back on an error."""
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def _insert(self, what: str, sql: str, values: tuple[str | int, ...]) -> None:
        try:
            with self._transaction() as db:
                db.execute(sql, values)
        except sqlite3.IntegrityError as error:
            raise AlreadyExists(f"{what} is already stored") from error

    def _bodies(self, sql: str, *values: str) -> list[str]:
        with closing(self._connect()) as db:
            return [str(row[0]) for row in db.execute(sql, values)]

    # RecordStore

    def create_work_item(self, item: WorkItem) -> None:
        self._insert(
            f"Work Item {item.id}",
            "INSERT INTO work_items (org_id, id, project_id, created_us, body)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                item.org_id,
                item.id,
                item.project_id,
                _micros(item.created_at),
                item.model_dump_json(),
            ),
        )

    def get_work_item(self, org_id: str, work_item_id: str) -> WorkItem:
        bodies = self._bodies(
            "SELECT body FROM work_items WHERE org_id = ? AND id = ?", org_id, work_item_id
        )
        if not bodies:
            raise NotFound(f"Work Item {work_item_id}")
        return WorkItem.model_validate_json(bodies[0])

    def update_work_item(self, before: WorkItem, after: WorkItem) -> None:
        key = (before.org_id, before.id)
        if key != (after.org_id, after.id):
            raise ValueError("An update can't change the org or the id")
        with self._transaction() as db:
            row = db.execute(
                "SELECT body FROM work_items WHERE org_id = ? AND id = ?", key
            ).fetchone()
            if row is None:
                raise NotFound(f"Work Item {before.id}")
            if WorkItem.model_validate_json(row[0]) != before:
                raise Conflict(f"Work Item {before.id} changed since it was read")
            db.execute(
                "UPDATE work_items SET project_id = ?, created_us = ?, body = ?"
                " WHERE org_id = ? AND id = ?",
                (after.project_id, _micros(after.created_at), after.model_dump_json(), *key),
            )

    def list_work_items(self, org_id: str, project_id: str) -> list[WorkItem]:
        bodies = self._bodies(
            "SELECT body FROM work_items WHERE org_id = ? AND project_id = ?"
            " ORDER BY created_us DESC, seq DESC",
            org_id,
            project_id,
        )
        return [WorkItem.model_validate_json(body) for body in bodies]

    def put_stage_run(self, run: StageRun) -> None:
        with self._transaction() as db:
            db.execute(
                "INSERT INTO stage_runs (org_id, work_item_id, id, body) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (org_id, work_item_id, id) DO UPDATE SET body = excluded.body",
                (run.org_id, run.work_item_id, run.id, run.model_dump_json()),
            )

    def list_stage_runs(self, org_id: str, work_item_id: str) -> list[StageRun]:
        bodies = self._bodies(
            "SELECT body FROM stage_runs WHERE org_id = ? AND work_item_id = ? ORDER BY seq",
            org_id,
            work_item_id,
        )
        return [StageRun.model_validate_json(body) for body in bodies]

    def add_decision(self, org_id: str, decision: Decision) -> None:
        self._insert(
            f"Decision {decision.id}",
            "INSERT INTO decisions (org_id, work_item_id, id, body) VALUES (?, ?, ?, ?)",
            (org_id, decision.work_item_id, decision.id, decision.model_dump_json()),
        )

    def list_decisions(self, org_id: str, work_item_id: str) -> list[Decision]:
        """In the order they were stored."""
        bodies = self._bodies(
            "SELECT body FROM decisions WHERE org_id = ? AND work_item_id = ? ORDER BY seq",
            org_id,
            work_item_id,
        )
        return [Decision.model_validate_json(body) for body in bodies]

    # LedgerStore

    def append(self, record: FeedbackRecord) -> None:
        self._insert(
            f"Feedback Record {record.id}",
            "INSERT INTO ledger (org_id, work_item_id, id, created_us, body)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                record.org_id,
                record.work_item_id,
                record.id,
                _micros(record.created_at),
                record.model_dump_json(),
            ),
        )

    def for_work_item(self, org_id: str, work_item_id: str) -> list[FeedbackRecord]:
        bodies = self._bodies(
            "SELECT body FROM ledger WHERE org_id = ? AND work_item_id = ?"
            " ORDER BY created_us, seq",
            org_id,
            work_item_id,
        )
        return [FeedbackRecord.model_validate_json(body) for body in bodies]

    # ArtifactStore

    def save(self, org_id: str, work_item_id: str, stage: Stage, content: ArtifactContent) -> str:
        with self._transaction() as db:
            row = db.execute(
                "SELECT COALESCE(MAX(version), 0) + 1 FROM artifacts"
                " WHERE org_id = ? AND work_item_id = ? AND stage = ?",
                (org_id, work_item_id, stage.value),
            ).fetchone()
            version = int(row[0])
            ref = f"{work_item_id}/{stage.value}/{version}"
            db.execute(
                "INSERT INTO artifacts (org_id, work_item_id, stage, version, ref, body)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (org_id, work_item_id, stage.value, version, ref, content.model_dump_json()),
            )
        return ref

    def load(self, org_id: str, ref: str) -> ArtifactContent:
        bodies = self._bodies(
            "SELECT body FROM artifacts WHERE org_id = ? AND ref = ?", org_id, ref
        )
        if not bodies:
            raise NotFound(f"Artifact {ref}")
        return artifact_adapter.validate_json(bodies[0])

    def list_refs(self, org_id: str, work_item_id: str) -> list[str]:
        return self._bodies(
            "SELECT ref FROM artifacts WHERE org_id = ? AND work_item_id = ? ORDER BY rowid",
            org_id,
            work_item_id,
        )

    # LockStore

    def acquire(self, name: str, owner: str, ttl: timedelta) -> Lease | None:
        """The current owner may take its lock again. Its older lease then stops working."""
        if ttl <= timedelta(0):
            raise ValueError("ttl must be positive")
        started = self._clock()
        lease = Lease(name=name, owner=owner, token=new_id(), expires_at=started + ttl)
        with self._transaction() as db:
            taken = db.execute(
                "INSERT INTO locks (name, owner, token, expires_us) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (name) DO UPDATE SET owner = excluded.owner,"
                " token = excluded.token, expires_us = excluded.expires_us"
                " WHERE locks.owner = excluded.owner OR locks.expires_us <= ?",
                (name, owner, lease.token, _micros(lease.expires_at), _micros(started)),
            ).rowcount
        return lease if taken else None

    def release(self, lease: Lease) -> None:
        with self._transaction() as db:
            db.execute("DELETE FROM locks WHERE name = ? AND token = ?", (lease.name, lease.token))
