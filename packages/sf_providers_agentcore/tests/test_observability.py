"""Sending traces to CloudWatch. No calls leave here."""

from types import SimpleNamespace
from typing import Any

import boto3  # pyright: ignore[reportMissingTypeStubs]
import pytest
from botocore.credentials import Credentials  # pyright: ignore[reportMissingTypeStubs]
from botocore.exceptions import (  # pyright: ignore[reportMissingTypeStubs]
    ClientError,
    EndpointConnectionError,
)
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
    ExportTraceServiceResponse,
)
from opentelemetry.sdk.trace.export import SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sf_core_sdk.telemetry import SCOPE, create_tracer_provider
from sf_providers_agentcore.observability import CloudWatchExporter, connect_traces

OFFLINE = EndpointConnectionError(endpoint_url="https://xray")


class Http:
    """Gives the prepared answers in turn, and then keeps saying 200."""

    def __init__(self, *answers: int | Exception, body: bytes = b"") -> None:
        self.body = body
        self.answers = list(answers)
        self.requests: list[Any] = []

    def send(self, request: Any) -> Any:
        self.requests.append(request)
        answer = self.answers.pop(0) if self.answers else 200
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(status_code=answer, content=self.body)


def make(http: Http, credentials: Any = None) -> tuple[CloudWatchExporter, list[float]]:
    waits: list[float] = []
    keys: Any = credentials or Credentials("test-id", "test-key", "test-token")
    return CloudWatchExporter(keys, "eu-west-1", http, waits.append), waits


def spans() -> Any:
    memory = InMemorySpanExporter()
    tracer = create_tracer_provider(memory).get_tracer(SCOPE)
    with tracer.start_as_current_span("invoke_agent coder@1", attributes={"session.id": "wi-1"}):
        pass
    return memory.get_finished_spans()


def test_it_sends_a_signed_request_that_aws_can_read() -> None:
    http = Http()
    exporter, _ = make(http)
    assert exporter.export(spans()) is SpanExportResult.SUCCESS
    assert (exporter.sent, exporter.lost, exporter.problem) == (1, 0, None)

    (request,) = http.requests
    assert (request.method, request.url) == (
        "POST",
        "https://xray.eu-west-1.amazonaws.com/v1/traces",
    )
    headers = {name.lower(): str(value) for name, value in dict(request.headers).items()}
    assert headers["content-type"] == "application/x-protobuf"
    assert "/eu-west-1/xray/aws4_request" in headers["authorization"]
    assert "test-key" not in str(headers)

    (group,) = ExportTraceServiceRequest.FromString(request.body).resource_spans
    resource = {fact.key: fact.value.string_value for fact in group.resource.attributes}
    assert resource == {
        "service.name": "softwarefactory",
        "aws.local.service": "softwarefactory",
        "aws.service.type": "gen_ai_agent",
    }
    (scope,) = group.scope_spans
    assert scope.scope.name.startswith("opentelemetry.instrumentation.")
    assert [span.name for span in scope.spans] == ["invoke_agent coder@1"]


@pytest.mark.parametrize("trouble", [503, 429, OFFLINE])
def test_it_tries_again_after_a_short_problem(trouble: int | Exception) -> None:
    exporter, waits = make(Http(trouble, trouble))
    assert exporter.export(spans()) is SpanExportResult.SUCCESS
    assert (waits, exporter.problem) == ([1.0, 2.0], None)


def test_it_gives_up_after_three_tries() -> None:
    http = Http(OFFLINE, OFFLINE, OFFLINE)
    exporter, _ = make(http)
    assert exporter.export(spans()) is SpanExportResult.FAILURE
    assert (len(http.requests), exporter.sent, exporter.lost) == (3, 0, 1)
    assert "Can't reach CloudWatch" in str(exporter.problem)


@pytest.mark.parametrize("body", [b"the reason", b"\x08\x07\x12\x0athe reason"])
def test_a_refusal_is_not_repeated(body: bytes) -> None:
    http = Http(403, body=body)
    exporter, _ = make(http)
    assert exporter.export(spans()) is SpanExportResult.FAILURE
    assert (len(http.requests), exporter.problem) == (1, "CloudWatch answered 403: the reason")


def test_spans_that_cloudwatch_leaves_out_are_counted() -> None:
    answer = ExportTraceServiceResponse()
    answer.partial_success.rejected_spans = 1
    answer.partial_success.error_message = "too old"
    exporter, _ = make(Http(body=answer.SerializeToString()))
    assert exporter.export([*spans(), *spans()]) is SpanExportResult.FAILURE
    assert (exporter.sent, exporter.lost) == (1, 1)
    assert "too old" in str(exporter.problem)


def test_a_sign_in_that_ends_during_the_run_does_not_raise() -> None:
    class Ended:
        def get_frozen_credentials(self) -> Any:
            details: Any = {"Error": {"Code": "ExpiredToken", "Message": "sign in again"}}
            raise ClientError(details, "AssumeRole")

    exporter, _ = make(Http(), Ended())
    assert exporter.export(spans()) is SpanExportResult.FAILURE
    assert "sign in again" in str(exporter.problem)


@pytest.mark.parametrize(
    ("credentials", "region", "message"),
    [
        (None, "us-east-1", "not signed in"),
        (Credentials("id", "key"), None, "no AWS Region"),
    ],
)
def test_a_missing_setup_is_explained_before_the_run(
    monkeypatch: pytest.MonkeyPatch, credentials: Any, region: str | None, message: str
) -> None:
    def session(region_name: str | None) -> Any:
        return SimpleNamespace(region_name=region, get_credentials=lambda: credentials)

    monkeypatch.setattr(boto3, "Session", session)
    with pytest.raises(ValueError, match=message):
        connect_traces()


def test_it_uses_the_active_sign_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    assert connect_traces("eu-west-1").region == "eu-west-1"
