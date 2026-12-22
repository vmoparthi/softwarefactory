"""The agent service and the client that calls it, connected without a network."""

import io
import json
from typing import Any

import pytest
from botocore.exceptions import (  # noqa: TID251  # pyright: ignore[reportMissingTypeStubs]
    ClientError,
    NoCredentialsError,
)
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sf_agent_runtime.service import AgentService, create_app
from sf_core.enums import Stage, WorkItemType
from sf_core.work import StageInput, WorkItem
from sf_core_sdk.interfaces import ModelFailed, ModelProvider, ModelRequest, ModelResponse
from sf_core_sdk.telemetry import create_tracer_provider
from sf_providers_agentcore.runtime import RemoteAgents
from sf_providers_local.demo import demo_answers
from sf_providers_local.model import FakeModel
from starlette.exceptions import HTTPException

ARN = "arn:aws:bedrock-agentcore:us-east-1:111122223333:runtime/agents-1"
ITEM = WorkItem(
    org_id="org",
    project_id="proj",
    type=WorkItemType.FEATURE,
    title="Words",
    intent="Count words",
    requested_by="ana",
)


class Broken:
    def __init__(self, error: Exception) -> None:
        self._error = error

    def complete(self, request: ModelRequest) -> ModelResponse:
        raise self._error


class Direct:
    """Stands in for AgentCore Runtime: hands the request straight to the service."""

    def __init__(self, service: AgentService) -> None:
        app: Any = create_app(service)
        self._handler = app.handlers["main"]
        self.requests: list[dict[str, Any]] = []

    def invoke_agent_runtime(self, **request: Any) -> dict[str, Any]:
        self.requests.append(request)
        reply = self._handler(json.loads(request["payload"]))
        return {"response": io.BytesIO(json.dumps(reply).encode())}


class Refusing:
    def __init__(self, error: Exception) -> None:
        self._error = error

    def invoke_agent_runtime(self, **request: Any) -> dict[str, Any]:
        raise self._error


def service(model: ModelProvider | None = None, spans: Any = None) -> AgentService:
    chosen = model or FakeModel(demo_answers())
    return AgentService(lambda: chosen, create_tracer_provider(spans))


def given(stage: Stage = Stage.DEFINE, **fields: Any) -> StageInput:
    return StageInput(work_item=ITEM, stage=stage, attempt=1, **fields)


def test_define_and_design_work_over_the_wire() -> None:
    client = Direct(service())
    agents = RemoteAgents(ARN, client)
    defined = agents.work(given())
    designed = agents.work(given(Stage.DESIGN, upstream=defined.artifacts))
    assert [a.type for a in defined.artifacts] == ["intake.brief", "requirements.prd"]
    assert designed.artifacts
    assert {r["runtimeSessionId"] for r in client.requests} == {ITEM.id}
    assert len(ITEM.id) >= 33  # AgentCore refuses shorter session ids


def test_traces_carry_the_session_id() -> None:
    spans = InMemorySpanExporter()
    service(spans=spans).handle(given().model_dump(mode="json"))
    agent = next(s for s in spans.get_finished_spans() if s.name.startswith("invoke_agent"))
    assert (agent.attributes or {})["session.id"] == ITEM.id


def test_each_request_connects_again_for_its_own_token_limit() -> None:
    connected: list[ModelProvider] = []

    def connect() -> ModelProvider:
        connected.append(FakeModel(demo_answers()))
        return connected[-1]

    subject = AgentService(connect, create_tracer_provider())
    for _ in range(2):
        subject.handle(given().model_dump(mode="json"))
    assert len(connected) == 2


def test_a_final_model_failure_reaches_the_caller_as_one() -> None:
    agents = RemoteAgents(ARN, Direct(service(Broken(ModelFailed("the token limit was reached")))))
    with pytest.raises(ModelFailed, match="token limit"):
        agents.work(given())


def test_other_errors_do_not_repeat_private_text() -> None:
    with pytest.raises(HTTPException) as caught:
        service(Broken(RuntimeError("PRIVATE"))).handle(given().model_dump(mode="json"))
    assert (caught.value.status_code, caught.value.detail) == (500, "RuntimeError")


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"stage": "define", "PRIVATE-value": "PRIVATE"}, "Wrong or missing"),
        (given(Stage.BUILD).model_dump(mode="json"), "build stage can't run here"),
    ],
)
def test_wrong_requests_are_refused(payload: dict[str, Any], message: str) -> None:
    with pytest.raises(HTTPException, match=message) as caught:
        service().handle(payload)
    assert caught.value.status_code == 400


def aws_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "no"}}, "InvokeAgentRuntime")


@pytest.mark.parametrize(
    ("error", "raised"),
    [
        (NoCredentialsError(), ModelFailed),
        (aws_error("AccessDeniedException"), ModelFailed),
        (aws_error("ThrottlingException"), ClientError),  # worth another try later
    ],
)
def test_aws_errors(error: Exception, raised: type[Exception]) -> None:
    with pytest.raises(raised):
        RemoteAgents(ARN, Refusing(error)).work(given())
