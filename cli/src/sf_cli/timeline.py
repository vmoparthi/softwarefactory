"""Turns saved spans into a timeline a person can read."""

from collections import defaultdict
from collections.abc import Iterator

from sf_core_sdk import telemetry
from sf_providers_local.traces import SavedSpan

_SHOWN = {"work", "checks", "review", "gate", "merge"}
_VERDICTS = {
    "pass": "passed",
    "rework": "sent back for another try",
    "person": "a person decides",
}


def timeline(spans: list[SavedSpan]) -> Iterator[str]:
    """One block per run: a Work Item that was stopped and started again has several."""
    runs: dict[str, list[SavedSpan]] = defaultdict(list)
    for span in spans:
        runs[span.context.trace_id].append(span)
    for number, run in enumerate(runs.values()):
        if number:
            yield ""
        yield from _run(run)


def _run(spans: list[SavedSpan]) -> Iterator[str]:
    calls: dict[str | None, list[SavedSpan]] = defaultdict(list)
    actions: dict[str, str] = {}
    # Model calls are inside an agent's span, which is inside the step.
    step_of = {
        span.context.span_id: span.parent_id
        for span in spans
        if span.attributes.get(telemetry.OPERATION) == telemetry.INVOKE_AGENT
    }
    for span in spans:
        if span.attributes.get(telemetry.OPERATION) == telemetry.CHAT:
            calls[step_of.get(span.parent_id or "", span.parent_id)].append(span)
        if telemetry.PERSON_ACTION in span.attributes:
            number = _operation(span).removeprefix("feedback:")
            actions[number] = str(span.attributes[telemetry.PERSON_ACTION])

    yield f"Trace {spans[0].context.trace_id.removeprefix('0x')}"
    current = ""
    waited = 0.0
    for span in spans:
        if span.attributes.get("durable.operation.subtype") == "WaitForCallback":
            waited += span.seconds
            action = actions.get(_operation(span).removeprefix("person:"), "no valid answer")
            yield _row("person", span, action)
            continue
        what = _operation(span).rpartition(":")[2]
        # Each try has its own span inside the step's span. Only those carry our facts.
        if telemetry.STAGE not in span.attributes or not (what in _SHOWN or span.failed):
            continue
        attempt = _operation(span).rpartition(":")[0]
        if attempt != current:
            current = attempt
            stage = str(span.attributes[telemetry.STAGE]).title()
            yield f"{stage}, try {span.attributes[telemetry.ATTEMPT]}"
        yield _row(what, span, ", ".join(_facts(span, calls[span.context.span_id])))

    every_call = [call for group in calls.values() for call in group]
    total = max(s.end_time for s in spans) - min(s.start_time for s in spans)
    yield f"Total {total.total_seconds():.1f} s, {waited:.1f} s of it waiting for a person"
    yield _model_use(every_call)


def _row(what: str, span: SavedSpan, facts: str) -> str:
    return f"  {what:<8} {span.seconds:>8.1f} s   {facts}".rstrip()


def _facts(span: SavedSpan, calls: list[SavedSpan]) -> Iterator[str]:
    facts = span.attributes
    if span.failed:
        yield f"failed ({span.error or 'unknown error'})"
    if telemetry.CHECKS_PASSED in facts:
        yield f"{facts[telemetry.CHECKS_PASSED]} passed"
    failed = facts.get(telemetry.CHECKS_FAILED)
    if isinstance(failed, list) and failed:
        yield f"failed: {', '.join(failed)}"
    if telemetry.REVIEW_SCORE in facts:
        yield f"score {facts[telemetry.REVIEW_SCORE]}"
    if facts.get(telemetry.REVIEW_BLOCKING):
        yield f"{facts[telemetry.REVIEW_BLOCKING]} blocking"
    if verdict := facts.get(telemetry.GATE_VERDICT):
        yield _VERDICTS.get(str(verdict), str(verdict))
    if calls:
        yield _model_use(calls)


def _model_use(calls: list[SavedSpan]) -> str:
    tokens_in = _total(calls, telemetry.INPUT_TOKENS)
    tokens_out = _total(calls, telemetry.OUTPUT_TOKENS)
    word = "call" if len(calls) == 1 else "calls"
    return f"{len(calls)} model {word} ({tokens_in} tokens in, {tokens_out} out)"


def _total(calls: list[SavedSpan], key: str) -> int:
    return sum(value for call in calls if isinstance(value := call.attributes.get(key), int))


def _operation(span: SavedSpan) -> str:
    return str(span.attributes.get("durable.operation.name", ""))
