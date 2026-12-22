"""The contracts accept a correct store and catch broken ones."""

import pytest
from sf_core.gates import FeedbackRecord
from sf_core_sdk.conformance import LedgerStoreContract
from sf_core_sdk.interfaces import AlreadyExists, LedgerStore


class MemoryLedger:
    def __init__(self) -> None:
        self.records: dict[tuple[str, str], FeedbackRecord] = {}

    def append(self, record: FeedbackRecord) -> None:
        if (record.org_id, record.id) in self.records:
            raise AlreadyExists(record.id)
        self.records[record.org_id, record.id] = record

    def for_work_item(self, org_id: str, work_item_id: str) -> list[FeedbackRecord]:
        found = [
            r for r in self.records.values() if (r.org_id, r.work_item_id) == (org_id, work_item_id)
        ]
        return sorted(found, key=lambda r: r.created_at)


class OverwritingLedger(MemoryLedger):
    def append(self, record: FeedbackRecord) -> None:
        self.records[record.org_id, record.id] = record


class LeakyLedger(MemoryLedger):
    def for_work_item(self, org_id: str, work_item_id: str) -> list[FeedbackRecord]:
        return [r for r in self.records.values() if r.work_item_id == work_item_id]


class TestMemoryLedger(LedgerStoreContract):
    @pytest.fixture
    def store(self) -> LedgerStore:
        return MemoryLedger()


def test_contract_catches_overwriting() -> None:
    with pytest.raises(pytest.fail.Exception):
        LedgerStoreContract().test_duplicate_record_is_refused(OverwritingLedger())


def test_contract_catches_a_leak_between_orgs() -> None:
    with pytest.raises(AssertionError):
        LedgerStoreContract().test_orgs_cannot_see_each_other(LeakyLedger())
