"""Stops a run before it gets expensive."""

from threading import Lock

from sf_core_sdk.interfaces import ModelFailed, ModelProvider, ModelRequest, ModelResponse


class TokenLimit:
    """Implements ModelProvider. Passes calls on until `limit` tokens are used, in and out.

    The call that crosses the limit still finishes, because its size is only known afterwards.
    """

    def __init__(self, models: ModelProvider, limit: int) -> None:
        self._models = models
        self._limit = limit
        self._used = 0
        self._lock = Lock()

    def complete(self, request: ModelRequest) -> ModelResponse:
        with self._lock:
            if self._used >= self._limit:
                raise ModelFailed(
                    f"This run used {self._used} tokens, and its limit is {self._limit}"
                )
        response = self._models.complete(request)
        with self._lock:
            self._used += response.input_tokens + response.output_tokens
        return response
