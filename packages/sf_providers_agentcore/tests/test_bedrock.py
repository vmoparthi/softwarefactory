"""The Bedrock provider, against the AWS SDK's own description of the API. No calls leave here."""

import json
from typing import Any

import boto3  # pyright: ignore[reportMissingTypeStubs]
import pytest
from botocore.stub import Stubber  # pyright: ignore[reportMissingTypeStubs]
from sf_core.enums import ModelTier
from sf_core_sdk.interfaces import ModelFailed, ModelProvider, ModelRequest
from sf_providers_agentcore.bedrock import BedrockChoice, BedrockModel, create_client, find_json

SCHEMA: dict[str, object] = {"type": "object", "properties": {"n": {"type": "integer"}}}
CHOICES = {
    ModelTier.FAST: BedrockChoice(id="vendor-a.small"),
    ModelTier.BALANCED: BedrockChoice(id="vendor-b.medium", max_output_tokens=5000),
    ModelTier.DEEP: BedrockChoice(
        id="arn:aws:bedrock:us-east-1:123456789012:inference-profile/vendor-c.large"
    ),
}


class Bedrock:
    def __init__(self) -> None:
        sdk: Any = boto3
        self.client: Any = sdk.client(
            "bedrock-runtime",
            region_name="us-east-1",
            aws_access_key_id="test",
            aws_secret_access_key="test",  # noqa: S106 - not a real one
        )
        self.stub: Any = Stubber(self.client)
        self.stub.activate()
        self.model: ModelProvider = BedrockModel(CHOICES, self.client)

    def replies(self, text: str, stop: str = "end_turn", **usage: int) -> None:
        content: list[dict[str, Any]] = [
            {"reasoningContent": {"reasoningText": {"text": 'I think {"n": 0}'}}},
            {"text": text},
        ]
        counts = {"inputTokens": 10, "outputTokens": 5, "totalTokens": 15, **usage}
        self.stub.add_response(
            "converse",
            {
                "output": {"message": {"role": "assistant", "content": content}},
                "stopReason": stop,
                "usage": counts,
                "metrics": {"latencyMs": 1},
            },
        )


@pytest.fixture
def bedrock() -> Bedrock:
    return Bedrock()


def request(tier: ModelTier = ModelTier.FAST, **tags: str) -> ModelRequest:
    return ModelRequest(
        task="a.b", tier=tier, system="Be brief", prompt="Hello", json_schema=SCHEMA, tags=tags
    )


def test_a_reply_becomes_data_with_its_size(bedrock: Bedrock) -> None:
    bedrock.replies('{"n": 1}', cacheReadInputTokens=100)
    response = bedrock.model.complete(request())
    assert response.data == {"n": 1}
    assert response.model == "vendor-a.small"
    assert (response.input_tokens, response.output_tokens) == (110, 5)


def test_what_is_sent(bedrock: Bedrock) -> None:
    sent: list[dict[str, Any]] = []
    reply = {
        "output": {"message": {"content": [{"text": "{}"}]}},
        "usage": {"inputTokens": 1, "outputTokens": 1},
    }

    class Recorder:
        def converse(self, **body: Any) -> dict[str, Any]:
            sent.append(body)
            return reply

    model = BedrockModel(CHOICES, Recorder())
    model.complete(request(ModelTier.FAST, project="caf\u00e9!"))
    model.complete(request(ModelTier.BALANCED))
    first, second = sent
    assert first["modelId"] == "vendor-a.small"
    assert first["system"][0]["text"].startswith("Be brief\n")
    assert first["system"][0]["text"].endswith(json.dumps(SCHEMA, separators=(",", ":")))
    assert first["messages"] == [{"role": "user", "content": [{"text": "Hello"}]}]
    assert first["requestMetadata"] == {"project": "caf__"}
    assert "inferenceConfig" not in first
    assert second["modelId"] == "vendor-b.medium"
    assert second["inferenceConfig"] == {"maxTokens": 5000}


def test_the_account_number_stays_out_of_the_model_name(bedrock: Bedrock) -> None:
    bedrock.replies("{}")
    assert bedrock.model.complete(request(ModelTier.DEEP)).model == "vendor-c.large"


@pytest.mark.parametrize("stop", ["max_tokens", "model_context_window_exceeded"])
def test_a_reply_that_was_cut_off_is_never_used(bedrock: Bedrock, stop: str) -> None:
    bedrock.replies('{"n": 1}', stop)
    with pytest.raises(ModelFailed, match="max_output_tokens"):
        bedrock.model.complete(request())


@pytest.mark.parametrize("stop", ["content_filtered", "guardrail_intervened"])
def test_a_blocked_reply_is_never_used(bedrock: Bedrock, stop: str) -> None:
    bedrock.replies('{"n": 1}', stop)
    with pytest.raises(ModelFailed, match="blocked"):
        bedrock.model.complete(request())


@pytest.mark.parametrize("code", ["AccessDeniedException", "ValidationException"])
def test_errors_that_stay_the_same_are_final(bedrock: Bedrock, code: str) -> None:
    bedrock.stub.add_client_error("converse", code, "Not allowed", 400)
    with pytest.raises(ModelFailed, match=rf"refused vendor-a\.small: {code}: Not allowed"):
        bedrock.model.complete(request())


def test_a_busy_service_is_not_final(bedrock: Bedrock) -> None:
    # 400, because the SDK retries a real 429 itself first, with pauses.
    bedrock.stub.add_client_error("converse", "SomethingTemporary", "Later", 400)
    with pytest.raises(Exception, match="Later") as raised:
        bedrock.model.complete(request())
    assert not isinstance(raised.value, ModelFailed)


def test_no_aws_sign_in_is_explained(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_PROFILE", "missing-profile")
    monkeypatch.setenv("AWS_CONFIG_FILE", "/dev/null")
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", "/dev/null")
    with pytest.raises(ModelFailed, match="AWS isn't set up"):
        create_client("us-east-1")


def test_every_tier_needs_a_model() -> None:
    with pytest.raises(ValueError, match="No model chosen for: deep, balanced"):
        BedrockModel({ModelTier.FAST: BedrockChoice(id="x")}, client=Bedrock().client)


@pytest.mark.parametrize(
    ("text", "data"),
    [
        ('{"n": 1}', {"n": 1}),
        ('```json\n{"n": 1}\n```', {"n": 1}),
        ('Use {braces}. Here it is: {"n": {"m": 2}} Done {"x": 1}', {"n": {"m": 2}}),
        ('{"code": "one\ntwo {not json}"}', {"code": "one\ntwo {not json}"}),
        ("Sorry, I can't", {}),
        ('{"n": 1', {}),
        ("[1, 2]", {}),
        ("{" * 5000, {}),
        ('{"a":' * 50_000, {}),
    ],
)
def test_finding_the_json(text: str, data: dict[str, object]) -> None:
    assert find_json(text) == data


def test_an_expired_aws_login_is_not_repeated() -> None:
    from botocore.exceptions import (  # pyright: ignore[reportMissingTypeStubs]
        LoginRefreshRequired,
    )

    class Expired:
        def converse(self, **request: Any) -> dict[str, Any]:
            raise LoginRefreshRequired

    model = BedrockModel({tier: BedrockChoice(id="vendor.model") for tier in ModelTier}, Expired())
    request = ModelRequest(
        task="t", tier=ModelTier.FAST, system="s", prompt="p", json_schema={}, tags={}
    )
    with pytest.raises(ModelFailed, match="aws login"):
        model.complete(request)
