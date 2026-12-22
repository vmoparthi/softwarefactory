"""Sends traces to Amazon CloudWatch, where AgentCore Observability shows them.

CloudWatch takes OpenTelemetry data directly, in requests signed with the AWS sign-in. Wrap the
exporter in `PrivateExporter`: it sends every attribute it gets.
"""

import time
from collections.abc import Callable, Sequence
from typing import Any, Protocol

import boto3  # pyright: ignore[reportMissingTypeStubs]
from botocore.auth import SigV4Auth  # pyright: ignore[reportMissingTypeStubs]
from botocore.awsrequest import AWSRequest  # pyright: ignore[reportMissingTypeStubs]
from botocore.exceptions import (  # pyright: ignore[reportMissingTypeStubs]
    BotoCoreError,
    ClientError,
)
from botocore.httpsession import URLLib3Session  # pyright: ignore[reportMissingTypeStubs]
from google.protobuf.message import DecodeError
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceResponse
from opentelemetry.proto.trace.v1.trace_pb2 import Status
from opentelemetry.sdk.resources import SERVICE_NAME
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult

TRIES = 3
_TRY_AGAIN = {429, 500, 502, 503, 504}
_TIMEOUT = (5, 10)  # seconds to connect, and to answer
_AWS_ERRORS = (BotoCoreError, ClientError)  # a sign-in that can't be renewed can raise either


class Http(Protocol):
    def send(self, request: Any) -> Any: ...


class _NotSent(Exception):
    pass


class CloudWatchExporter(SpanExporter):
    """Never raises. What went wrong is in `problem`, for the person who started the run."""

    def __init__(
        self,
        credentials: Any,
        region: str,
        http: Http | None = None,
        wait: Callable[[float], None] = time.sleep,
    ) -> None:
        self.region = region
        self.sent = 0
        self.lost = 0
        self.problem: str | None = None
        self._url = f"https://xray.{region}.amazonaws.com/v1/traces"
        self._credentials = credentials
        self._http: Http = http or URLLib3Session(timeout=_TIMEOUT)
        self._wait = wait

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        try:
            lost = self._send(_encode(spans))
        except _NotSent as error:
            self.problem = str(error)
            lost = len(spans)
        self.lost += lost
        self.sent += len(spans) - lost
        return SpanExportResult.FAILURE if lost else SpanExportResult.SUCCESS

    def _send(self, body: bytes) -> int:
        """How many spans CloudWatch left out."""
        problem = ""
        for number in range(TRIES):
            if number:
                self._wait(2.0 ** (number - 1))
            try:
                # Signed again for every try, because a signature is only valid for minutes.
                reply = self._http.send(self._sign(body))
            except _AWS_ERRORS as error:
                problem = f"Can't reach CloudWatch: {error}"
                continue
            if reply.status_code < 300:
                return self._left_out(reply.content)
            problem = f"CloudWatch answered {reply.status_code}: {_reason(reply.content)}"
            if reply.status_code not in _TRY_AGAIN:
                break
        raise _NotSent(problem)

    def _left_out(self, body: bytes) -> int:
        try:
            result = ExportTraceServiceResponse.FromString(body).partial_success
        except DecodeError:
            return 0
        if result.rejected_spans:
            self.problem = f"CloudWatch left some out: {result.error_message[:300]}"
        return result.rejected_spans

    def _sign(self, body: bytes) -> Any:
        headers = {"Content-Type": "application/x-protobuf"}
        request: Any = AWSRequest(method="POST", url=self._url, data=body, headers=headers)
        signer: Any = SigV4Auth(self._credentials.get_frozen_credentials(), "xray", self.region)
        signer.add_auth(request)
        return request.prepare()


def connect_traces(region: str | None = None) -> CloudWatchExporter:
    """Uses the AWS profile or role that is active. ValueError, with a message for people."""
    try:
        session: Any = boto3.Session(region_name=region)
        credentials = session.get_credentials()
        if credentials is not None:
            credentials.get_frozen_credentials()  # an expired sign-in fails here, before the run
    except _AWS_ERRORS as error:
        raise ValueError(f"Can't send traces to CloudWatch: {error}") from error
    if credentials is None:
        raise ValueError("Can't send traces to CloudWatch: not signed in to AWS")
    if session.region_name is None:
        raise ValueError("Can't send traces to CloudWatch: no AWS Region is set")
    return CloudWatchExporter(credentials, session.region_name)


def _reason(body: bytes) -> str:
    """Errors come as a google.rpc.Status, which has its message in the same place as this one."""
    try:
        message = Status.FromString(body).message
    except DecodeError:
        message = ""
    return (message or body.decode(errors="replace"))[:300]


def _encode(spans: Sequence[ReadableSpan]) -> bytes:
    message = encode_spans(spans)
    for group in message.resource_spans:
        facts = group.resource.attributes
        service = next((fact.value.string_value for fact in facts if fact.key == SERVICE_NAME), "")
        # AWS's own OpenTelemetry library adds these to mark a service as an AI agent.
        for key, value in {
            "aws.local.service": service,
            "aws.service.type": "gen_ai_agent",
        }.items():
            facts.add(key=key).value.string_value = value
    return message.SerializeToString()
