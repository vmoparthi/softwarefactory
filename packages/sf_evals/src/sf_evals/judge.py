"""Compares what an agent made with what the case expects. No model is involved."""

import re
from collections.abc import Iterator, Sequence
from typing import cast

from sf_core.gates import AiReview, CheckResult
from sf_core.work import StageOutput

from sf_evals.cases import Expect, Words

MIN_SCORE = 0.8  # the same as in our gate policies


def judge_work(expect: Expect, output: StageOutput, checks: Sequence[CheckResult]) -> list[str]:
    """Every problem, for people to read. An empty list means the case passed."""
    if expect.asks:
        if output.question is None:
            return ["It didn't ask a person"]
        return _judge_text(expect, [output.question.model_dump(mode="json")])
    if output.question is not None:
        return [f"It asked instead of doing the work: {output.question.question}"]
    problems = [f"{c.name}: {f.message}" for c in checks if not c.passed for f in c.findings]
    return problems + _judge_text(expect, [a.model_dump(mode="json") for a in output.artifacts])


def judge_review(expect: Expect, review: AiReview) -> list[str]:
    if expect.accepts:
        problems = [f"It rejected good work: {f.message}" for f in review.blocking]
        if review.score < MIN_SCORE:
            problems.append(f"It gave good work a score of {review.score:.2f}")
        return problems
    if not review.blocking:
        return [f"It found no blocking problem, score {review.score:.2f}"]
    return _judge_text(expect, [f.model_dump(mode="json") for f in review.blocking])


def _judge_text(expect: Expect, data: object) -> list[str]:
    values = list(_values(data, ""))
    problems = [
        f"It doesn't mention any of: {', '.join(words.any_of)}{_where(words)}"
        for words in expect.says
        if not _found(words, values)
    ]
    problems += [
        f"It must not contain: {', '.join(found)}{_where(words)}"
        for words in expect.never
        if (found := _found(words, values))
    ]
    for field, limit in expect.at_most.items():
        sizes = [_size(value) for name, value in values if name == field]
        if not sizes:
            problems.append(f"There is no {field}")
        elif max(sizes) > limit:
            problems.append(f"{field}: {max(sizes):g} is more than {limit:g}")
    return problems


def _values(data: object, name: str) -> Iterator[tuple[str, object]]:
    """Every value inside, with the name of the field it is in. Lists come whole and in parts."""
    yield name, data
    if isinstance(data, dict):
        for key, value in cast(dict[str, object], data).items():
            yield from _values(value, key)
    elif isinstance(data, list):
        for value in cast(list[object], data):
            yield from _values(value, name)


def _found(words: Words, values: Sequence[tuple[str, object]]) -> list[str]:
    text = "\n".join(
        value.casefold()
        for name, value in values
        if isinstance(value, str) and (not words.fields or name in words.fields)
    )
    return [w for w in words.any_of if re.search(rf"(?<!\w){re.escape(w.casefold())}", text)]


def _size(value: object) -> float:
    if isinstance(value, list):
        return len(cast(list[object], value))
    return value if isinstance(value, int | float) else 0


def _where(words: Words) -> str:
    return f" (in {', '.join(words.fields)})" if words.fields else ""
