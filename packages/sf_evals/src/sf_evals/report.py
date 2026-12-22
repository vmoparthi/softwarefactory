"""The result of one eval run, and how it differs from an earlier one."""

from collections.abc import Iterable
from datetime import datetime

from pydantic import Field
from sf_core.base import Model, now

from sf_evals.run import CaseResult, Status


class Report(Model):
    """Saved as a file, so a later run can be compared with it."""

    schema_version: int = 1
    created_at: datetime = Field(default_factory=now)
    models: dict[str, str]
    results: list[CaseResult]


class Change(Model):
    case: str
    before: float
    after: float


def pass_rates(results: Iterable[CaseResult]) -> dict[str, float]:
    """The share of runs that passed, per case. Runs that tested nothing don't count."""
    runs: dict[str, list[bool]] = {}
    for result in results:
        if result.status is not Status.NOT_TESTED:
            runs.setdefault(result.case, []).append(result.status is Status.PASSED)
    return {case: sum(passed) / len(passed) for case, passed in sorted(runs.items())}


def compare(before: Report, after: Report) -> list[Change]:
    """Cases with another pass rate. Only cases that both runs tested."""
    old, new = pass_rates(before.results), pass_rates(after.results)
    return [
        Change(case=case, before=old[case], after=new[case])
        for case in new
        if case in old and old[case] != new[case]
    ]
