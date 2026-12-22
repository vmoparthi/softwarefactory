"""Traces, in the OpenTelemetry format, so any tool that reads it can show them.

What goes in: names, timings, token counts, scores and results.
What stays out: prompts, answers, code, file paths, comments and people's names.
"""

from collections.abc import Mapping, Sequence

from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import Event, ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from opentelemetry.trace import Status, get_current_span

SERVICE = "softwarefactory"
# AgentCore Evaluations only reads spans whose scope starts with "opentelemetry.instrumentation.".
SCOPE = f"opentelemetry.instrumentation.{SERVICE}"

ORG = "sf.org"
PROJECT = "sf.project"
WORK_ITEM = "sf.work_item"
STAGE = "sf.stage"
ATTEMPT = "sf.attempt"
CHECKS_PASSED = "sf.checks.passed"
CHECKS_FAILED = "sf.checks.failed"  # names of the checks
REVIEW_SCORE = "sf.review.score"
REVIEW_BLOCKING = "sf.review.blocking"
GATE_VERDICT = "sf.gate.verdict"
PERSON_ACTION = "sf.person.action"
TASK = "sf.task"
TIER = "sf.model.tier"
REPAIR = "sf.model.repair"
# From OpenTelemetry's conventions, so tools such as AgentCore Observability understand them.
SESSION = "session.id"  # the Work Item, which groups all its runs
OPERATION = "gen_ai.operation.name"
INVOKE_AGENT = "invoke_agent"
CHAT = "chat"
AGENT = "gen_ai.agent.name"
MODEL = "gen_ai.response.model"
INPUT_TOKENS = "gen_ai.usage.input_tokens"
OUTPUT_TOKENS = "gen_ai.usage.output_tokens"

type Value = str | int | float | bool | Sequence[str]


def mark(attributes: Mapping[str, Value]) -> None:
    """Add facts to the step that is running now. Does nothing when tracing is off."""
    get_current_span().set_attributes(attributes)


class PrivateExporter(SpanExporter):
    """Drops error messages and stack traces, because they can quote prompts or code.

    The type of the error stays. The full message is in the pipeline's own records.
    """

    def __init__(self, exporter: SpanExporter) -> None:
        self._exporter = exporter

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        return self._exporter.export([_without_messages(span) for span in spans])

    def shutdown(self) -> None:
        self._exporter.shutdown()

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return self._exporter.force_flush(timeout_millis)


def create_tracer_provider(
    exporter: SpanExporter | None = None, remote: SpanExporter | None = None
) -> TracerProvider:
    """Sends each span to `exporter` as soon as it ends, without private text.

    `remote` gets the same spans in batches from another thread, so a slow network doesn't slow
    the run. Call `force_flush` at the end to send the last batch.
    """
    provider = TracerProvider(resource=Resource({SERVICE_NAME: SERVICE}))
    if exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(PrivateExporter(exporter)))
    if remote is not None:
        provider.add_span_processor(BatchSpanProcessor(PrivateExporter(remote)))
    return provider


def _without_messages(span: ReadableSpan) -> ReadableSpan:
    events = [
        Event(
            event.name,
            {k: v for k, v in (event.attributes or {}).items() if k == "exception.type"},
            event.timestamp,
        )
        for event in span.events
    ]
    return ReadableSpan(
        name=span.name,
        context=span.context,
        parent=span.parent,
        resource=span.resource,
        attributes=span.attributes,
        events=events,
        links=span.links,
        kind=span.kind,
        status=Status(span.status.status_code),
        start_time=span.start_time,
        end_time=span.end_time,
        instrumentation_scope=span.instrumentation_scope,
    )
