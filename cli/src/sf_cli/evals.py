"""Chooses test cases for `sf eval`, and describes the results."""

from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

from pydantic import ValidationError
from sf_evals import CaseResult, Report, Status, compare, load_cases, pass_rates
from sf_evals.cases import LoadedCase

_LABELS = {Status.PASSED: "passed", Status.FAILED: "FAILED", Status.NOT_TESTED: "not tested"}


def choose(names: Sequence[str]) -> list[LoadedCase]:
    """Cases whose name starts with one of `names`. ValueError, with all names, if one is wrong."""
    cases = load_cases()
    if unknown := [n for n in names if not any(c.name.startswith(n) for c in cases)]:
        known = "\n".join(f"  {case.name}" for case in cases)
        raise ValueError(f"No test case starts with: {', '.join(unknown)}. There are:\n{known}")
    return [case for case in cases if not names or case.name.startswith(tuple(names))]


def load_report(path: Path) -> Report:
    try:
        return Report.model_validate_json(path.read_bytes())
    except OSError as error:
        raise ValueError(f"Can't read {path}: {error.strerror}") from None
    except ValidationError:
        raise ValueError(f"{path} isn't a result of sf eval") from None


def describe(result: CaseResult) -> Iterator[str]:
    tokens = result.input_tokens + result.output_tokens
    yield f"{_LABELS[result.status]:<11} {result.case}  {result.seconds:.0f} s, {tokens} tokens"
    yield from (f"            - {problem}" for problem in result.problems)


def summary(results: Sequence[CaseResult]) -> Iterator[str]:
    """Passed runs per kind of agent, taken from the start of the case names."""
    for group in ("define", "design", "build", "review"):
        tested = [
            r
            for r in results
            if r.case.startswith(f"{group}-") and r.status is not Status.NOT_TESTED
        ]
        if tested:
            passed = sum(r.status is Status.PASSED for r in tested)
            yield f"{group.title():<8} {passed} of {len(tested)} passed"
    if missing := sum(r.status is Status.NOT_TESTED for r in results):
        yield f"{missing} runs could not be tested"
    tokens = sum(r.input_tokens + r.output_tokens for r in results)
    yield f"Tokens   {tokens}"


def differences(before: Report, after: Report) -> tuple[list[str], bool]:
    """What changed for people to read, and whether any case got worse."""
    changes = compare(before, after)
    lines = [
        f"{'worse' if c.after < c.before else 'better':<7} {c.case}: "
        f"{c.before:.0%} -> {c.after:.0%} passed"
        for c in changes
    ]
    both = pass_rates(before.results).keys() & pass_rates(after.results).keys()
    lines.append(f"{len(both) - len(changes)} of {len(both)} cases are the same as before")
    return lines, any(c.after < c.before for c in changes)


def all_tested(results: Iterable[CaseResult]) -> bool:
    return all(r.status is not Status.NOT_TESTED for r in results)


def all_passed(results: Iterable[CaseResult]) -> bool:
    return all(r.status is Status.PASSED for r in results)
