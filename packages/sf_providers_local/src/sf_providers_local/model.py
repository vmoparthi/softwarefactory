"""A model that plays back prepared answers, so runs need no network and cost nothing."""

from collections import Counter
from collections.abc import Mapping, Sequence
from copy import deepcopy
from threading import Lock

from sf_core_sdk.interfaces import ModelRequest, ModelResponse


class FakeModel:
    """Implements ModelProvider.

    An answer is one dict, or a sequence that is played in order and then repeats its last item.
    """

    def __init__(self, answers: Mapping[str, dict[str, object] | Sequence[dict[str, object]]]):
        self._answers = {
            task: [answer] if isinstance(answer, dict) else list(answer)
            for task, answer in answers.items()
        }
        empty = [task for task, answer in self._answers.items() if not answer]
        if empty:
            raise ValueError(f"No answers in the sequence for: {', '.join(empty)}")
        self._played: Counter[str] = Counter()
        self._lock = Lock()
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        with self._lock:
            self.requests.append(request)
            if request.task not in self._answers:
                known = ", ".join(sorted(self._answers))
                raise KeyError(f"FakeModel has no answer for task '{request.task}'. Known: {known}")
            answers = self._answers[request.task]
            data = deepcopy(answers[min(self._played[request.task], len(answers) - 1)])
            self._played[request.task] += 1
        return ModelResponse(
            data=data,
            model="fake",
            input_tokens=_tokens(request.system + request.prompt),
            output_tokens=_tokens(repr(data)),
        )


def _tokens(text: str) -> int:
    """Made up, but always the same for the same text."""
    return len(text) // 4 + 1
