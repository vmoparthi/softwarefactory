"""Takes one try of a stage, lets the agents work on it, and returns what they made.

AgentCore Runtime starts one isolated session per Work Item and sends each request to it.
"""

import os
from collections.abc import Callable, Sequence
from typing import Any

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from opentelemetry.sdk.trace import TracerProvider
from pydantic import ValidationError
from sf_agents import StageTeam
from sf_core.artifacts import CodeChange
from sf_core.enums import Stage
from sf_core.gates import CheckResult
from sf_core.work import StageInput
from sf_core_sdk.interfaces import ModelFailed, ModelProvider
from sf_core_sdk.telemetry import SCOPE, create_tracer_provider
from sf_providers_agentcore.observability import connect_traces
from sf_providers_agentcore.runtime import SETTINGS
from sf_providers_agentcore.settings import ModelSettings
from starlette.exceptions import HTTPException

READY = (Stage.DEFINE, Stage.DESIGN)  # Build needs a Git workspace, which comes later


class NoWorkspace:
    """Implements Workspace for stages that don't change code."""

    def commit(self, work_item_id: str, change: CodeChange) -> CodeChange:
        raise NotImplementedError

    def run_checks(self, change: CodeChange) -> Sequence[CheckResult]:
        raise NotImplementedError

    def merge(self, change: CodeChange) -> str:
        raise NotImplementedError


class AgentService:
    def __init__(self, connect: Callable[[], ModelProvider], tracing: TracerProvider) -> None:
        self._connect = connect  # called for every request, so each has its own token limit
        self._tracing = tracing

    def handle(self, payload: dict[str, Any]) -> dict[str, Any]:
        """`output`, or `failed` with a reason if trying again won't help."""
        try:
            given = StageInput.model_validate(payload)
        except ValidationError as error:
            fields = {".".join(map(str, e["loc"])) or "request" for e in error.errors()}
            raise HTTPException(400, f"Wrong or missing: {', '.join(sorted(fields))}") from None
        if given.stage not in READY:
            raise HTTPException(400, f"The {given.stage.value} stage can't run here yet")
        team = StageTeam(self._connect(), NoWorkspace(), self._tracing.get_tracer(SCOPE))
        try:
            output = team.work(given)
        except ModelFailed as error:
            return {"failed": str(error)}
        except Exception as error:
            # The library logs what it is given, and error messages can quote prompts.
            raise HTTPException(500, type(error).__name__) from None
        finally:
            self._tracing.force_flush()  # the session may be paused after the reply
        return {"output": output.model_dump(mode="json")}


def create_app(service: AgentService) -> BedrockAgentCoreApp:
    app = BedrockAgentCoreApp()
    entrypoint: Any = app.entrypoint  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]

    @entrypoint
    def invoke(payload: dict[str, Any]) -> dict[str, Any]:  # pyright: ignore[reportUnusedFunction]
        return service.handle(payload)

    return app


def main() -> None:
    settings = ModelSettings.model_validate_json(os.environ[SETTINGS])
    tracing = create_tracer_provider(remote=connect_traces(settings.region))
    app = create_app(AgentService(settings.connect, tracing))
    run: Any = app.run  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    run(host="0.0.0.0")  # noqa: S104 - only AgentCore Runtime can reach the container


if __name__ == "__main__":
    main()
