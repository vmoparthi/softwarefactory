"""Any text model in Amazon Bedrock, through its Converse API (ADR-0011).

The reply format goes into the instructions, not into Bedrock's own JSON mode or tool use. Those
work with some models only, and refuse formats as large as ours. The agents check every reply
anyway, and ask once for a repair.
"""

import json
import re
from collections.abc import Mapping
from typing import Any, Protocol

import boto3  # pyright: ignore[reportMissingTypeStubs]
from botocore.config import Config  # pyright: ignore[reportMissingTypeStubs]
from botocore.exceptions import (  # pyright: ignore[reportMissingTypeStubs]
    ClientError,
    LoginError,
    NoCredentialsError,
    NoRegionError,
    ProfileNotFound,
    TokenRetrievalError,
    UnauthorizedSSOTokenError,
)
from pydantic import Field
from sf_core.base import Model, NonEmpty
from sf_core.enums import ModelTier
from sf_core_sdk.interfaces import ModelFailed, ModelRequest, ModelResponse

READ_SECONDS = 900  # long replies come back in one piece

_FORMAT = """\
Reply with one JSON object and nothing else: no explanation and no Markdown. It must match this
JSON Schema:
"""
_CUT_OFF = {"max_tokens", "model_context_window_exceeded"}
_BLOCKED = {"content_filtered", "guardrail_intervened"}
# The same request would fail in the same way.
_FINAL_ERRORS = {
    "AccessDeniedException",
    "ExpiredTokenException",
    "ResourceNotFoundException",
    "UnrecognizedClientException",
    "ValidationException",
}
_NOT_SIGNED_IN = (
    LoginError,
    NoCredentialsError,
    ProfileNotFound,
    TokenRetrievalError,
    UnauthorizedSSOTokenError,
)
_MAX_BROKEN = 200  # brackets that start no JSON. More means the model was stuck
_BAD_TAG = re.compile(r"[^a-zA-Z0-9\s:_@$#=/+,.-]")


class BedrockChoice(Model):
    """Which model to use for a tier."""

    id: NonEmpty = Field(description="A Bedrock model id, inference profile id or ARN")
    max_output_tokens: int | None = Field(
        default=None, gt=0, description="Leave out for the model's own default"
    )


class Client(Protocol):
    def converse(self, **request: Any) -> dict[str, Any]: ...


def create_client(region: str | None = None) -> Client:
    """Uses the AWS profile or role that is active. We never see or store the keys."""
    config = Config(
        connect_timeout=10,
        read_timeout=READ_SECONDS,
        retries={"mode": "standard", "total_max_attempts": 4},
    )
    try:
        session: Any = boto3.Session(region_name=region)
        return session.client("bedrock-runtime", config=config)
    except (NoRegionError, *_NOT_SIGNED_IN) as error:
        raise ModelFailed(f"AWS isn't set up: {error}") from error


class BedrockModel:
    """Implements ModelProvider."""

    def __init__(self, choices: Mapping[ModelTier, BedrockChoice], client: Client) -> None:
        missing = [tier.value for tier in ModelTier if tier not in choices]
        if missing:
            raise ValueError(f"No model chosen for: {', '.join(missing)}")
        self._choices = dict(choices)
        self._client = client

    def complete(self, request: ModelRequest) -> ModelResponse:
        choice = self._choices[request.tier]
        name = choice.id.rpartition("/")[2]  # an ARN has the account number in it
        schema = json.dumps(request.json_schema, separators=(",", ":"))
        body: dict[str, Any] = {
            "modelId": choice.id,
            "system": [{"text": f"{request.system}\n\n{_FORMAT}{schema}"}],
            "messages": [{"role": "user", "content": [{"text": request.prompt}]}],
            "requestMetadata": {
                key: _BAD_TAG.sub("_", value)[:256] for key, value in request.tags.items()
            },
        }
        if choice.max_output_tokens is not None:
            body["inferenceConfig"] = {"maxTokens": choice.max_output_tokens}
        try:
            reply = self._client.converse(**body)
        except _NOT_SIGNED_IN as error:
            raise ModelFailed(f"Not signed in to AWS: {error}") from error
        except ClientError as error:
            response: Any = error.response  # pyright: ignore[reportUnknownMemberType]
            details: dict[str, Any] = response.get("Error", {})
            if details.get("Code") in _FINAL_ERRORS:
                message = f"Bedrock refused {name}: {details['Code']}: {details.get('Message')}"
                raise ModelFailed(message) from error
            raise

        stop = reply.get("stopReason")
        if stop in _CUT_OFF:
            raise ModelFailed(
                f"The reply of {name} to {request.task} was cut off ({stop}). "
                "Set a higher max_output_tokens, or choose a model that allows longer replies."
            )
        if stop in _BLOCKED:
            raise ModelFailed(f"The reply of {name} to {request.task} was blocked ({stop})")
        content = reply["output"]["message"]["content"]
        usage = reply["usage"]
        cached = usage.get("cacheReadInputTokens", 0) + usage.get("cacheWriteInputTokens", 0)
        return ModelResponse(
            data=find_json("".join(block.get("text", "") for block in content)),
            model=name,
            input_tokens=usage["inputTokens"] + cached,
            output_tokens=usage["outputTokens"],
        )


def find_json(text: str) -> dict[str, object]:
    """The largest JSON object in the text, because some models talk around it.

    Empty if there is none. That never matches a reply format, so the agent asks for a repair.
    """
    decoder = json.JSONDecoder(strict=False)  # allows real line breaks inside strings
    best: dict[str, object] = {}
    size = 0
    broken = 0
    start = text.find("{")
    while start != -1 and broken < _MAX_BROKEN:
        end = start + 1
        try:
            found, end = decoder.raw_decode(text, start)
        except (ValueError, RecursionError):
            broken += 1
        else:
            if end - start > size:
                best, size = found, end - start
        start = text.find("{", end)
    return best
