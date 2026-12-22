"""Runs Work Items in the background, for the Console on this computer.

Every Work Item has its own folder, with the same content as a folder from `sf new`.
"""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Lock, Thread

from sf_api.models import (
    Answer,
    Info,
    StoredArtifact,
    WorkItemDetail,
    WorkItemSummary,
)
from sf_core.enums import HumanAction, WorkItemState
from sf_core.gates import Comment, HumanResponse
from sf_core.work import WorkItem, move_work_item
from sf_core_sdk.interfaces import Conflict, NotFound
from sf_orchestrator import ReviewRequest
from sf_providers_local.stores import SqliteStore
from sf_providers_local.traces import read_spans

from sf_cli.local import TRACES, LocalFactory, Stopped
from sf_cli.timeline import timeline

ORG = "local"
MAX_OPEN = 10  # runs at once, also those that wait for you
_STOP_SECONDS = 5

type CreateFactory = Callable[[Path], LocalFactory]
type CreateItem = Callable[[str], WorkItem]


@dataclass
class _Run:
    """One background run, and the question it is waiting on."""

    stop: Event = field(default_factory=Event)
    answers: Queue[HumanResponse] = field(default_factory=Queue[HumanResponse])
    review: ReviewRequest | None = None
    thread: Thread | None = None

    def ask(self, request: ReviewRequest) -> HumanResponse:
        self.review = request
        while not self.stop.is_set():
            try:
                return self.answers.get(timeout=0.1)
            except Empty:
                continue
        raise Stopped


class LocalConsole:
    """Implements Factory, which the API uses."""

    def __init__(
        self, home: Path, info: Info, create_item: CreateItem, create_factory: CreateFactory
    ) -> None:
        """ValueError if another Console uses this folder."""
        self._home = home.resolve()
        self._info = info
        self._create_item = create_item
        self._create_factory = create_factory
        self._lock = Lock()  # guards the four below, and the review of each run
        self._folders: dict[str, Path] = {}
        self._stores: dict[str, SqliteStore] = {}
        self._runs: dict[str, _Run] = {}
        self._errors: dict[str, str] = {}
        self._home.mkdir(parents=True, exist_ok=True)
        self._claim = _claim(self._home)
        for path in self._home.glob("*/factory.db"):
            self._open_folder(path.parent)

    def _open_folder(self, folder: Path) -> None:
        store = SqliteStore(folder / "factory.db")
        try:
            item = store.get_work_item(ORG, folder.name)
        except NotFound:
            return
        self._folders[item.id], self._stores[item.id] = folder, store
        if item.state in (WorkItemState.READY, WorkItemState.IN_PROGRESS):
            self._errors[item.id] = "The Console was closed before this finished."
            _block(store, item)

    def close(self) -> None:
        """Stops every run. A model call that is under way still finishes, but isn't used."""
        with self._lock:
            runs = list(self._runs.values())
        for run in runs:
            run.stop.set()
        for run in runs:
            if run.thread is not None:
                run.thread.join(_STOP_SECONDS)
        self._claim.close()

    def info(self) -> Info:
        return self._info

    def list_work_items(self) -> list[WorkItemSummary]:
        with self._lock:
            ids = list(self._stores)
        found = [self._summary(work_item_id) for work_item_id in ids]
        return sorted(found, key=lambda summary: summary.item.created_at, reverse=True)

    def get_work_item(self, work_item_id: str) -> WorkItemDetail:
        store = self._store(work_item_id)
        with self._lock:
            run = self._runs.get(work_item_id)
            review = run.review if run else None
            error = self._errors.get(work_item_id)
            folder = self._folders[work_item_id]
        return WorkItemDetail(
            summary=self._summary(work_item_id),
            stage_runs=store.list_stage_runs(ORG, work_item_id),
            artifacts=_artifacts(store, work_item_id, review.artifact_refs if review else []),
            review=review,
            feedback=store.for_work_item(ORG, work_item_id),
            timeline=_timeline(folder / TRACES),
            location=str(folder),
            error=error,
        )

    def start(self, request: str) -> WorkItemSummary:
        item = self._create_item(request)
        with self._lock:
            self._check_room()
            folder = self._home / item.id
            store = SqliteStore(folder / "factory.db")
            store.create_work_item(item)
            self._folders[item.id], self._stores[item.id] = folder, store
            self._launch(item)
        return self._summary(item.id)

    def start_again(self, work_item_id: str) -> WorkItemSummary:
        store = self._store(work_item_id)
        with self._lock:
            item = store.get_work_item(ORG, work_item_id)
            if work_item_id in self._runs or item.state is not WorkItemState.BLOCKED:
                raise Conflict("Only a Work Item that is blocked can start again")
            self._check_room()
            self._errors.pop(work_item_id, None)
            self._launch(item)
        return self._summary(work_item_id)

    def answer(self, work_item_id: str, answer: Answer) -> None:
        self._store(work_item_id)
        with self._lock:
            run = self._runs.get(work_item_id)
            review = run.review if run else None
            if run is None or review is None or review.callback_id != answer.callback_id:
                raise Conflict("This was already answered. Look at the newest version")
            if answer.action not in review.allowed:
                raise Conflict(f"'{answer.action.value}' is not possible here")
            run.review = None
            run.answers.put(_response(answer, review))

    def _store(self, work_item_id: str) -> SqliteStore:
        """Ids are looked up and never become a path, so they can't point outside the folder."""
        with self._lock:
            store = self._stores.get(work_item_id)
        if store is None:
            raise NotFound("There is no such Work Item")
        return store

    def _summary(self, work_item_id: str) -> WorkItemSummary:
        store = self._store(work_item_id)
        with self._lock:
            run = self._runs.get(work_item_id)
            review = run.review if run else None
        stages = store.list_stage_runs(ORG, work_item_id)
        return WorkItemSummary(
            item=store.get_work_item(ORG, work_item_id),
            stage=review.stage if review else stages[-1].stage if stages else None,
            needs_you=review is not None,
            running=run is not None,
        )

    def _check_room(self) -> None:
        if len(self._runs) >= MAX_OPEN:
            raise Conflict(f"{MAX_OPEN} Work Items are open. Finish one of them first")

    def _launch(self, item: WorkItem) -> None:
        run = _Run()
        run.thread = Thread(target=self._work, args=(item, run), name=item.id, daemon=True)
        self._runs[item.id] = run
        run.thread.start()

    def _work(self, item: WorkItem, run: _Run) -> None:
        store = self._stores[item.id]
        problem: str | None = None
        try:
            self._create_factory(self._folders[item.id]).resume(item, run.ask, stop=run.stop)
        except Stopped:
            pass  # the next Console shows it as blocked
        except Exception as error:  # whatever it is, the person must see it
            problem = str(error) or type(error).__name__
            _block(store, store.get_work_item(ORG, item.id))
        finally:
            with self._lock:
                del self._runs[item.id]
                if problem is not None:
                    self._errors[item.id] = problem


def _claim(home: Path) -> sqlite3.Connection:
    """An open transaction is a lock that works on every system and ends with the process."""
    claim = sqlite3.connect(
        home / "console.lock", timeout=0, isolation_level=None, check_same_thread=False
    )
    try:
        claim.execute("BEGIN EXCLUSIVE")
    except sqlite3.OperationalError:
        claim.close()
        raise ValueError(f"Another Console is using {home}") from None
    return claim


def _block(store: SqliteStore, item: WorkItem) -> None:
    """A Work Item can only become blocked once it is in progress."""
    if item.state is WorkItemState.READY:
        started = move_work_item(item, WorkItemState.IN_PROGRESS)
        store.update_work_item(item, started)
        item = started
    if item.state is WorkItemState.IN_PROGRESS:
        store.update_work_item(item, move_work_item(item, WorkItemState.BLOCKED))


def _artifacts(store: SqliteStore, work_item_id: str, asked: list[str]) -> list[StoredArtifact]:
    """What a person is asked about, and the newest of every other type."""
    found: dict[str, StoredArtifact] = {}
    newest = [ref for ref in reversed(store.list_refs(ORG, work_item_id)) if ref not in asked]
    for ref in [*asked, *newest]:
        content = store.load(ORG, ref)
        found.setdefault(content.type, StoredArtifact(ref=ref, content=content))
    return list(found.values())


def _timeline(path: Path) -> list[str]:
    try:
        spans = read_spans(path)
    except (OSError, ValueError):
        return []
    return list(timeline(spans)) if spans else []


def _response(answer: Answer, review: ReviewRequest) -> HumanResponse:
    wants_comment = answer.action in (HumanAction.REQUEST_CHANGES, HumanAction.REROUTE)
    return HumanResponse(
        action=answer.action,
        user_id="you",
        roles=review.roles,  # working alone, you hold every role
        comments=[Comment(text=answer.comment.strip())] if wants_comment else [],
        target_stage=answer.target_stage if answer.action is HumanAction.REROUTE else None,
        answer=answer.decision.strip() if answer.action is HumanAction.DECIDE else None,
    )
