"""Calls the agents that run in AgentCore Runtime (services/agent_runtime)."""

import json
from typing import Any, Protocol

import boto3  # pyright: ignore[reportMissingTypeStubs]
from botocore.config import Config  # pyright: ignore[reportMissingTypeStubs]
from botocore.exceptions import ClientError  # pyright: ignore[reportMissingTypeStubs]
from sf_core.work import StageInput, StageOutput
from sf_core_sdk.interfaces import ModelFailed

from sf_providers_agentcore.bedrock import FINAL_ERRORS, NOT_SIGNED_IN

SETTINGS = "SF_MODEL_SETTINGS"  # the service reads ModelSettings from this variable
READ_SECONDS = 900  # the longest that AgentCore Runtime lets a request take


class Client(Protocol):
    def invoke_agent_runtime(self, **request: Any) -> dict[str, Any]: ...


def create_client(region: str) -> Client:
    # Never repeated here: a second call would pay for the same work again.
    config = Config(
        connect_timeout=10, read_timeout=READ_SECONDS, retries={"total_max_attempts": 1}
    )
    sdk: Any = boto3
    return sdk.client("bedrock-agentcore", region_name=region, config=config)


class RemoteAgents:
    def __init__(self, runtime_arn: str, client: Client) -> None:
        self._arn = runtime_arn
        self._client = client

    def work(self, given: StageInput) -> StageOutput:
        """ModelFailed if trying again won't help."""
        try:
            reply = self._client.invoke_agent_runtime(
                agentRuntimeArn=self._arn,
                # One session per Work Item. Traces use the same id, which Evaluations relies on.
                runtimeSessionId=given.work_item.id,
                contentType="application/json",
                accept="application/json",
                payload=given.model_dump_json().encode(),
            )
        except NOT_SIGNED_IN as error:
            raise ModelFailed(f"Not signed in to AWS: {error}") from error
        except ClientError as error:
            details: Any = error.response  # pyright: ignore[reportUnknownMemberType]
            if details["Error"]["Code"] in FINAL_ERRORS:
                raise ModelFailed(f"AgentCore refused the request: {error}") from error
            raise
        data: dict[str, Any] = json.loads(reply["response"].read())
        if "failed" in data:
            raise ModelFailed(data["failed"])
        return StageOutput.model_validate(data["output"])
