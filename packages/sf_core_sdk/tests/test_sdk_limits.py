import pytest
from sf_core.enums import ModelTier
from sf_core_sdk.interfaces import ModelFailed, ModelRequest, ModelResponse
from sf_core_sdk.limits import TokenLimit


class Model:
    calls = 0

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.calls += 1
        return ModelResponse(data={}, model="m", input_tokens=60, output_tokens=10)


def test_no_new_calls_after_the_limit() -> None:
    model = Model()
    limited = TokenLimit(model, 100)
    request = ModelRequest(task="t", tier=ModelTier.FAST, system="s", prompt="p", json_schema={})
    limited.complete(request)
    limited.complete(request)
    with pytest.raises(ModelFailed, match="used 140 tokens, and its limit is 100"):
        limited.complete(request)
    assert model.calls == 2
