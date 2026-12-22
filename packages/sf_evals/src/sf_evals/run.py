"""Runs the cases with real agents, and any model."""

import tempfile
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from enum import StrEnum
from pathlib import Path
from time import monotonic

from pydantic import Field
from sf_agents import InvalidOutput, StageTeam
from sf_agents.checks import find
from sf_core.artifacts import CodeChange, FileContent
from sf_core.base import Model, NonEmpty
from sf_core.gates import AiReview
from sf_core.work import StageInput, StageOutput
from sf_core_sdk.interfaces import ModelProvider, ModelRequest, ModelResponse, Workspace

from sf_evals.cases import LoadedCase
from sf_evals.judge import judge_review, judge_work

HIDDEN_TESTS = "tests/test_hidden_by_evals.py"
_LONGEST = 500  # characters of one problem


class Status(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    NOT_TESTED = "not_tested"  # something else went wrong, which says nothing about the agent


class CaseResult(Model):
    case: NonEmpty
    run: int = Field(ge=1)
    status: Status
    problems: list[str] = []
    seconds: float
    input_tokens: int
    output_tokens: int
    output: StageOutput | None = None
    review: AiReview | None = None


class _Counted:
    """Implements ModelProvider, and counts the tokens of one case."""

    def __init__(self, models: ModelProvider) -> None:
        self._models = models
        self.input_tokens = self.output_tokens = 0

    def complete(self, request: ModelRequest) -> ModelResponse:
        response = self._models.complete(request)
        self.input_tokens += response.input_tokens
        self.output_tokens += response.output_tokens
        return response


class _BadChange(Exception):
    """The agent's files can't become a commit."""


def run_cases(
    cases: Sequence[LoadedCase],
    models: Callable[[LoadedCase], ModelProvider],
    workspace: Callable[[Path], Workspace],
    rule: str = "",
    repeat: int = 1,
    parallel: int = 1,
) -> Iterator[CaseResult]:
    """Results come as they finish. Stop early by closing the iterator: nothing new starts."""
    pool = ThreadPoolExecutor(max_workers=parallel)
    try:
        waiting = [
            pool.submit(_run, case, run, models(case), workspace, rule)
            for run in range(1, repeat + 1)
            for case in cases
        ]
        for done in as_completed(waiting):
            yield done.result()
    finally:
        pool.shutdown(cancel_futures=True)


def _run(
    loaded: LoadedCase,
    run: int,
    models: ModelProvider,
    workspace: Callable[[Path], Workspace],
    rule: str,
) -> CaseResult:
    counted = _Counted(models)
    start = monotonic()
    output: StageOutput | None = None
    review: AiReview | None = None
    try:
        with tempfile.TemporaryDirectory(prefix="sf-eval-") as folder:
            place = workspace(Path(folder) / "project")
            team = StageTeam(counted, place)
            given = loaded.given(f"{loaded.name}-{run}", rule)
            expect = loaded.case.expect
            if loaded.case.review:
                review = team.review(given, loaded.under_review())
                problems = judge_review(expect, review)
            else:
                output = _work(team, given)
                checks = [] if output.question else team.check(given, output)
                problems = judge_work(expect, output, checks)
                change = find(output.artifacts, CodeChange)
                if expect.hidden_tests and change and not output.question:
                    problems += _hidden_problems(place, change, expect.hidden_tests)
        status = Status.FAILED if problems else Status.PASSED
    except (InvalidOutput, _BadChange) as error:
        status, problems = Status.FAILED, [str(error)]
    except Exception as error:  # one broken case must not lose the results of the others
        status, problems = Status.NOT_TESTED, [f"{type(error).__name__}: {error}"]
    return CaseResult(
        case=loaded.name,
        run=run,
        status=status,
        problems=[problem[:_LONGEST] for problem in problems],
        seconds=round(monotonic() - start, 1),
        input_tokens=counted.input_tokens,
        output_tokens=counted.output_tokens,
        output=output,
        review=review,
    )


def _work(team: StageTeam, given: StageInput) -> StageOutput:
    try:
        return team.work(given)
    except ValueError as error:
        raise _BadChange(f"The work can't be used: {error}") from error


def _hidden_problems(place: Workspace, change: CodeChange, tests: str) -> list[str]:
    """Run our own tests on the agent's code, as a separate commit."""
    files = [file for file in change.files if file.path != HIDDEN_TESTS]
    files.append(FileContent(path=HIDDEN_TESTS, content=tests))
    commit = place.commit("hidden-tests", change.model_copy(update={"files": files}))
    result = next((r for r in place.run_checks(commit) if r.name == "tests"), None)
    if result is None:
        return ["The hidden tests didn't run"]
    ran = any(test.startswith(HIDDEN_TESTS) for test in result.evidence)
    if result.passed and not ran:
        return ["The hidden tests didn't run"]
    # Failures of the agent's own tests are already in the checks.
    ours = [f for f in result.findings if (f.location or HIDDEN_TESTS).startswith(HIDDEN_TESTS)]
    return [f"Hidden test {(f.location or '').split('::')[-1]}: {f.message}" for f in ours]
