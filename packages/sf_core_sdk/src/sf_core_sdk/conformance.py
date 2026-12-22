"""Contract tests that every storage provider must pass.

Subclass a contract in a test module, name the subclass `Test...` and override its `store`
fixture. Needs the `testing` extra, because this is the only module that imports pytest.
"""
# ruff: noqa: S101 - these are pytest tests, so they use assert

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from sf_core.artifacts import IntakeBrief
from sf_core.enums import (
    GateMode,
    HumanAction,
    Stage,
    StageRunState,
    Undo,
    WorkItemState,
    WorkItemType,
)
from sf_core.gates import Decision, FeedbackRecord, HumanResponse
from sf_core.work import StageRun, WorkItem

from sf_core_sdk.interfaces import (
    AlreadyExists,
    ArtifactStore,
    Conflict,
    Lease,
    LedgerStore,
    LockStore,
    NotFound,
    RecordStore,
)

START = datetime(2026, 1, 1, tzinfo=UTC)


def _item(item_id: str = "w-1", org: str = "org-a", project: str = "p-1", age: int = 0) -> WorkItem:
    """`age` is in minutes: a higher number was created earlier."""
    return WorkItem(
        id=item_id,
        org_id=org,
        project_id=project,
        type=WorkItemType.FEATURE,
        title=f"Title for {org}",
        intent="Count words",
        requested_by="user-1",
        created_at=START - timedelta(minutes=age),
    )


def _run(run_id: str, org: str = "org-a", work_item: str = "w-1") -> StageRun:
    return StageRun(id=run_id, org_id=org, work_item_id=work_item, stage=Stage.DEFINE)


def _decision(decision_id: str, work_item: str = "w-1", chosen: str = "yes") -> Decision:
    return Decision(
        id=decision_id,
        work_item_id=work_item,
        stage=Stage.DESIGN,
        question="Keep it small?",
        chosen=chosen,
        undo=Undo.EASY,
        decided_by="user-1",
        by_person=True,
    )


def _feedback(
    record_id: str, org: str = "org-a", work_item: str = "w-1", age: int = 0
) -> FeedbackRecord:
    return FeedbackRecord(
        id=record_id,
        org_id=org,
        project_id="p-1",
        work_item_id=work_item,
        stage=Stage.DEFINE,
        attempt=1,
        mode=GateMode.HUMAN_APPROVAL,
        response=HumanResponse(action=HumanAction.APPROVE, user_id="user-1"),
        created_at=START - timedelta(minutes=age),
    )


def _brief(problem: str = "Counting by hand is slow") -> IntakeBrief:
    return IntakeBrief(problem=problem, goals=["Count words"], project_type="library")


def _race[T](*calls: Callable[[], T]) -> list[T]:
    """Run the calls in threads that all start at the same moment."""
    barrier = Barrier(len(calls))

    def start(call: Callable[[], T]) -> T:
        barrier.wait(timeout=10)
        return call()

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(start, calls))


class RecordStoreContract:
    @pytest.fixture
    def store(self) -> RecordStore:
        raise NotImplementedError("Override the store fixture")

    def test_work_item_round_trip(self, store: RecordStore) -> None:
        store.create_work_item(_item())
        assert store.get_work_item("org-a", "w-1") == _item()

    def test_missing_work_item_is_not_found(self, store: RecordStore) -> None:
        with pytest.raises(NotFound):
            store.get_work_item("org-a", "missing")
        with pytest.raises(NotFound):
            store.update_work_item(_item(), _item())

    def test_duplicate_work_item_is_refused(self, store: RecordStore) -> None:
        store.create_work_item(_item())
        with pytest.raises(AlreadyExists):
            store.create_work_item(_item())

    def test_orgs_cannot_see_each_other(self, store: RecordStore) -> None:
        store.create_work_item(_item())
        store.put_stage_run(_run("r-1"))
        store.add_decision("org-a", _decision("d-1"))

        with pytest.raises(NotFound):
            store.get_work_item("org-b", "w-1")
        with pytest.raises(NotFound):
            store.update_work_item(_item(org="org-b"), _item(org="org-b"))
        assert store.list_work_items("org-b", "p-1") == []
        assert store.list_stage_runs("org-b", "w-1") == []
        assert store.list_decisions("org-b", "w-1") == []

    def test_orgs_can_use_the_same_ids(self, store: RecordStore) -> None:
        for org in ("org-a", "org-b"):
            store.create_work_item(_item(org=org))
            store.put_stage_run(_run("r-1", org=org))
            store.add_decision(org, _decision("d-1", chosen=org))
        for org in ("org-a", "org-b"):
            assert store.get_work_item(org, "w-1") == _item(org=org)
            assert store.list_stage_runs(org, "w-1") == [_run("r-1", org=org)]
            assert store.list_decisions(org, "w-1") == [_decision("d-1", chosen=org)]

    def test_update_from_a_stale_copy_conflicts(self, store: RecordStore) -> None:
        before = _item()
        after = before.model_copy(update={"state": WorkItemState.IN_PROGRESS})
        store.create_work_item(before)
        store.update_work_item(before, after)
        with pytest.raises(Conflict):
            store.update_work_item(before, before.model_copy(update={"title": "Too late"}))
        assert store.get_work_item("org-a", "w-1") == after

    def test_racing_updates_have_one_winner(self, store: RecordStore) -> None:
        before = _item()
        store.create_work_item(before)

        def update(title: str) -> str | None:
            try:
                store.update_work_item(before, before.model_copy(update={"title": title}))
            except Conflict:
                return None
            return title

        winners = [t for t in _race(lambda: update("one"), lambda: update("two")) if t]
        assert winners == [store.get_work_item("org-a", "w-1").title]

    def test_work_items_are_newest_first(self, store: RecordStore) -> None:
        middle, newest, oldest = _item("w-1", age=5), _item("w-2", age=1), _item("w-3", age=9)
        for item in (middle, newest, oldest, _item("w-4", project="p-2")):
            store.create_work_item(item)
        assert store.list_work_items("org-a", "p-1") == [newest, middle, oldest]

    def test_stage_runs_keep_their_first_position(self, store: RecordStore) -> None:
        first, second = _run("r-2"), _run("r-1")
        store.put_stage_run(first)
        store.put_stage_run(second)
        store.put_stage_run(_run("r-3", work_item="w-2"))
        changed = first.model_copy(update={"state": StageRunState.RUNNING})
        store.put_stage_run(changed)
        assert store.list_stage_runs("org-a", "w-1") == [changed, second]

    def test_duplicate_decision_is_refused(self, store: RecordStore) -> None:
        store.add_decision("org-a", _decision("d-1"))
        for again in (_decision("d-1"), _decision("d-1", chosen="no")):
            with pytest.raises(AlreadyExists):
                store.add_decision("org-a", again)
        assert store.list_decisions("org-a", "w-1") == [_decision("d-1")]

    def test_decisions_are_listed_per_work_item(self, store: RecordStore) -> None:
        store.add_decision("org-a", _decision("d-1"))
        store.add_decision("org-a", _decision("d-2", work_item="w-2"))
        assert store.list_decisions("org-a", "w-2") == [_decision("d-2", work_item="w-2")]


class LedgerStoreContract:
    @pytest.fixture
    def store(self) -> LedgerStore:
        raise NotImplementedError("Override the store fixture")

    def test_records_are_oldest_first(self, store: LedgerStore) -> None:
        middle, newest, oldest = (
            _feedback("f-1", age=5),
            _feedback("f-2", age=1),
            _feedback("f-3", age=9),
        )
        for record in (middle, newest, oldest, _feedback("f-4", work_item="w-2")):
            store.append(record)
        assert store.for_work_item("org-a", "w-1") == [oldest, middle, newest]

    def test_duplicate_record_is_refused(self, store: LedgerStore) -> None:
        store.append(_feedback("f-1"))
        for again in (_feedback("f-1"), _feedback("f-1", age=3)):
            with pytest.raises(AlreadyExists):
                store.append(again)
        assert store.for_work_item("org-a", "w-1") == [_feedback("f-1")]

    def test_orgs_cannot_see_each_other(self, store: LedgerStore) -> None:
        store.append(_feedback("f-1"))
        assert store.for_work_item("org-b", "w-1") == []
        store.append(_feedback("f-1", org="org-b"))
        assert store.for_work_item("org-a", "w-1") == [_feedback("f-1")]
        assert store.for_work_item("org-b", "w-1") == [_feedback("f-1", org="org-b")]


class ArtifactStoreContract:
    @pytest.fixture
    def store(self) -> ArtifactStore:
        raise NotImplementedError("Override the store fixture")

    def test_saving_again_keeps_the_old_version(self, store: ArtifactStore) -> None:
        old = store.save("org-a", "w-1", Stage.DEFINE, _brief("old"))
        new = store.save("org-a", "w-1", Stage.DEFINE, _brief("new"))
        assert old != new
        assert store.load("org-a", old) == _brief("old")
        assert store.load("org-a", new) == _brief("new")

    def test_refs_differ_between_work_items_and_stages(self, store: ArtifactStore) -> None:
        refs = {
            store.save("org-a", work_item, stage, _brief())
            for work_item in ("w-1", "w-2")
            for stage in (Stage.DEFINE, Stage.DESIGN)
        }
        assert len(refs) == 4

    def test_refs_are_listed_oldest_first(self, store: ArtifactStore) -> None:
        saved = [
            store.save("org-a", "w-1", stage, _brief())
            for stage in (Stage.DESIGN, Stage.DEFINE, Stage.DESIGN)
        ]
        store.save("org-a", "w-2", Stage.DEFINE, _brief())
        assert store.list_refs("org-a", "w-1") == saved
        assert store.list_refs("org-b", "w-1") == []

    def test_missing_ref_is_not_found(self, store: ArtifactStore) -> None:
        with pytest.raises(NotFound):
            store.load("org-a", "missing")

    def test_orgs_cannot_see_each_other(self, store: ArtifactStore) -> None:
        ref = store.save("org-a", "w-1", Stage.DEFINE, _brief("secret"))
        with pytest.raises(NotFound):
            store.load("org-b", ref)
        other = store.save("org-b", "w-1", Stage.DEFINE, _brief("other"))
        assert store.load("org-a", ref) == _brief("secret")
        assert store.load("org-b", other) == _brief("other")

    def test_racing_saves_get_different_refs(self, store: ArtifactStore) -> None:
        def save(problem: str) -> str:
            return store.save("org-a", "w-1", Stage.DEFINE, _brief(problem))

        one, two = _race(lambda: save("one"), lambda: save("two"))
        assert store.load("org-a", one) == _brief("one")
        assert store.load("org-a", two) == _brief("two")


class LockStoreContract:
    ttl = timedelta(minutes=5)
    short_ttl = timedelta(milliseconds=100)
    """Raise this for a provider whose clock is coarser."""

    @pytest.fixture
    def store(self) -> LockStore:
        raise NotImplementedError("Override the store fixture")

    def _expired_lease(self, store: LockStore) -> Lease:
        lease = store.acquire("deploy", "one", self.short_ttl)
        assert lease is not None
        time.sleep(self.short_ttl.total_seconds() * 1.5)
        return lease

    def test_held_lock_is_refused(self, store: LockStore) -> None:
        lease = store.acquire("deploy", "one", self.ttl)
        assert lease is not None
        assert (lease.name, lease.owner) == ("deploy", "one")
        assert store.acquire("deploy", "two", self.ttl) is None
        assert store.acquire("other", "two", self.ttl) is not None

    def test_released_lock_can_be_taken(self, store: LockStore) -> None:
        lease = store.acquire("deploy", "one", self.ttl)
        assert lease is not None
        store.release(lease)
        store.release(lease)
        assert store.acquire("deploy", "two", self.ttl) is not None

    def test_owner_can_take_its_lock_again(self, store: LockStore) -> None:
        """A retried step gets its lock back, and its older lease stops working."""
        old = store.acquire("deploy", "one", self.ttl)
        new = store.acquire("deploy", "one", self.ttl)
        assert old is not None
        assert new is not None
        store.release(old)
        assert store.acquire("deploy", "two", self.ttl) is None
        store.release(new)
        assert store.acquire("deploy", "two", self.ttl) is not None

    def test_expired_lock_can_be_taken(self, store: LockStore) -> None:
        self._expired_lease(store)
        assert store.acquire("deploy", "two", self.ttl) is not None

    def test_stale_release_does_nothing(self, store: LockStore) -> None:
        stale = self._expired_lease(store)
        assert store.acquire("deploy", "two", self.ttl) is not None
        store.release(stale)
        assert store.acquire("deploy", "three", self.ttl) is None

    def test_racing_threads_have_one_winner(self, store: LockStore) -> None:
        for number in range(10):
            name = f"lock-{number}"
            leases = _race(
                lambda name=name: store.acquire(name, "one", self.ttl),
                lambda name=name: store.acquire(name, "two", self.ttl),
            )
            assert sum(lease is not None for lease in leases) == 1
