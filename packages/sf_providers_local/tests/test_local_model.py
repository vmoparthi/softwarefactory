from concurrent.futures import ThreadPoolExecutor

import pytest
from sf_core.enums import ModelTier
from sf_core_sdk.interfaces import ModelProvider, ModelRequest
from sf_providers_local.model import FakeModel


def request(task: str) -> ModelRequest:
    return ModelRequest(
        task=task, tier=ModelTier.FAST, system="Be brief", prompt="Hello", json_schema={}
    )


def test_one_answer_repeats_with_stable_token_counts() -> None:
    model: ModelProvider = FakeModel({"a": {"n": 1}})
    first, second = model.complete(request("a")), model.complete(request("a"))
    assert first == second
    assert first.data == {"n": 1}
    assert first.model == "fake"
    assert first.input_tokens > 0
    assert first.output_tokens > 0


def test_a_sequence_plays_in_order_and_repeats_its_last_answer() -> None:
    model = FakeModel({"a": [{"n": 1}, {"n": 2}], "b": {"n": 9}})
    played = [model.complete(request(task)).data["n"] for task in ("a", "b", "a", "a")]
    assert played == [1, 9, 2, 2]
    assert [r.task for r in model.requests] == ["a", "b", "a", "a"]


def test_changing_a_response_does_not_change_the_next_one() -> None:
    model = FakeModel({"a": {"n": 1}})
    model.complete(request("a")).data["n"] = 2
    assert model.complete(request("a")).data == {"n": 1}


def test_unknown_task_names_the_task() -> None:
    with pytest.raises(KeyError, match="no answer for task 'missing'"):
        FakeModel({"a": {}}).complete(request("missing"))


def test_empty_sequence_is_refused() -> None:
    with pytest.raises(ValueError, match="No answers in the sequence for: a"):
        FakeModel({"a": []})


def test_threads_each_get_their_own_turn() -> None:
    model = FakeModel({"a": [{"n": n} for n in range(100)]})
    with ThreadPoolExecutor(8) as pool:
        responses = list(pool.map(model.complete, [request("a")] * 100))
    assert {response.data["n"] for response in responses} == set(range(100))
