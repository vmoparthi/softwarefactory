import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sf_core.artifacts import IntakeBrief
from sf_core.enums import GateMode, HumanAction, Stage, WorkItemType
from sf_core.gates import FeedbackRecord, HumanResponse
from sf_core.work import WorkItem
from sf_core_sdk.conformance import (
    ArtifactStoreContract,
    LedgerStoreContract,
    LockStoreContract,
    RecordStoreContract,
)
from sf_providers_local.stores import SqliteStore

ITEM = WorkItem(
    org_id="org-a",
    project_id="p-1",
    type=WorkItemType.FEATURE,
    title="Count words",
    intent="Count words",
    requested_by="user-1",
)
RECORD = FeedbackRecord(
    id="f-1",
    org_id="org-a",
    project_id="p-1",
    work_item_id="w-1",
    stage=Stage.DEFINE,
    attempt=1,
    mode=GateMode.HUMAN_APPROVAL,
    response=HumanResponse(action=HumanAction.APPROVE, user_id="user-1"),
)
BRIEF = IntakeBrief(problem="Slow", goals=["Fast"], project_type="library")


class TestSqliteRecords(RecordStoreContract):
    @pytest.fixture
    def store(self, tmp_path: Path) -> SqliteStore:
        return SqliteStore(tmp_path / "factory.db")


class TestSqliteLedger(LedgerStoreContract):
    @pytest.fixture
    def store(self, tmp_path: Path) -> SqliteStore:
        return SqliteStore(tmp_path / "factory.db")


class TestSqliteArtifacts(ArtifactStoreContract):
    @pytest.fixture
    def store(self, tmp_path: Path) -> SqliteStore:
        return SqliteStore(tmp_path / "factory.db")


class TestSqliteLocks(LockStoreContract):
    @pytest.fixture
    def store(self, tmp_path: Path) -> SqliteStore:
        return SqliteStore(tmp_path / "factory.db")


def test_data_survives_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "new" / "factory.db"
    store = SqliteStore(path)
    store.create_work_item(ITEM)
    store.append(RECORD)
    ref = store.save("org-a", ITEM.id, Stage.DEFINE, BRIEF)
    assert store.acquire("deploy", "one", timedelta(minutes=5))

    again = SqliteStore(path)
    assert again.get_work_item("org-a", ITEM.id) == ITEM
    assert again.for_work_item("org-a", "w-1") == [RECORD]
    assert again.load("org-a", ref) == BRIEF
    assert again.acquire("deploy", "two", timedelta(minutes=5)) is None


def test_update_cannot_move_an_item_to_another_org(tmp_path: Path) -> None:
    store = SqliteStore(tmp_path / "factory.db")
    store.create_work_item(ITEM)
    with pytest.raises(ValueError, match="org"):
        store.update_work_item(ITEM, ITEM.model_copy(update={"org_id": "org-b"}))


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE ledger SET body = 'changed'",
        "DELETE FROM ledger",
        "INSERT OR REPLACE INTO ledger (org_id, work_item_id, id, created_us, body)"
        " VALUES ('org-a', 'w-1', 'f-1', 0, 'changed')",
        "INSERT OR REPLACE INTO ledger (seq, org_id, work_item_id, id, created_us, body)"
        " VALUES (1, 'org-a', 'w-1', 'f-2', 0, 'changed')",
    ],
)
def test_the_database_refuses_ledger_edits(tmp_path: Path, sql: str) -> None:
    store = SqliteStore(tmp_path / "factory.db")
    store.append(RECORD)
    with closing(sqlite3.connect(tmp_path / "factory.db")) as db:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute(sql)
        db.commit()
    assert store.for_work_item("org-a", "w-1") == [RECORD]


def test_locks_use_the_given_clock(tmp_path: Path) -> None:
    current = [datetime(2026, 1, 1, tzinfo=UTC)]
    store = SqliteStore(tmp_path / "factory.db", clock=lambda: current[0])
    lease = store.acquire("deploy", "one", timedelta(minutes=5))
    assert lease is not None
    assert lease.expires_at == current[0] + timedelta(minutes=5)

    current[0] = lease.expires_at - timedelta(microseconds=1)
    assert store.acquire("deploy", "two", timedelta(minutes=5)) is None
    current[0] = lease.expires_at
    assert store.acquire("deploy", "two", timedelta(minutes=5)) is not None


def test_a_lock_needs_a_positive_ttl(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="ttl"):
        SqliteStore(tmp_path / "factory.db").acquire("deploy", "one", timedelta(0))


def test_processes_can_share_the_file(tmp_path: Path) -> None:
    """Every process creates the store and writes at the same time. Nothing is lost."""
    script = """
import sys
from datetime import timedelta
from pathlib import Path
from sf_core.artifacts import IntakeBrief
from sf_core.enums import Stage
from sf_providers_local.stores import SqliteStore

store = SqliteStore(Path(sys.argv[1]))
brief = IntakeBrief(problem="Slow", goals=["Fast"], project_type="library")
for _ in range(20):
    store.save("org-a", "w-1", Stage.DEFINE, brief)
print(store.acquire("deploy", sys.argv[2], timedelta(minutes=5)) is not None)
"""
    path = tmp_path / "factory.db"
    processes = [
        subprocess.Popen(
            [sys.executable, "-c", script, str(path), f"owner-{n}"],
            stdout=subprocess.PIPE,
            text=True,
        )
        for n in range(4)
    ]
    outputs = [process.communicate(timeout=60)[0].strip() for process in processes]
    assert sorted(outputs) == ["False", "False", "False", "True"]
    assert SqliteStore(path).save("org-a", "w-1", Stage.DEFINE, BRIEF) == "w-1/define/81"
