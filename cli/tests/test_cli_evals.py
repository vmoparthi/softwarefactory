"""`sf eval` with a prepared model."""

import json
from pathlib import Path
from typing import Any

import pytest
from sf_cli import main
from sf_core_sdk.interfaces import ModelFailed, ModelRequest, ModelResponse
from sf_providers_agentcore.settings import ModelSettings
from sf_providers_local.sandbox import NoSandbox
from typer.testing import CliRunner

SETTINGS = ModelSettings.model_validate(
    {"provider": "bedrock", "models": {"fast": "m-1", "balanced": "m-2", "deep": "m-3"}}
)


class Reviewer:
    score = 0.95

    def complete(self, request: ModelRequest) -> ModelResponse:
        finding = {"key": "k", "message": "bad\x1b[2J"}
        data: dict[str, Any] = {
            "score": self.score,
            "findings": [finding] if self.score < 0.8 else [],
        }
        return ModelResponse(data=data, model="m", input_tokens=10, output_tokens=5)


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Reviewer:
    reviewer = Reviewer()
    monkeypatch.chdir(tmp_path)

    def connect(path: Path) -> tuple[ModelSettings, Reviewer]:
        return SETTINGS, reviewer

    monkeypatch.setattr(main, "_connect_models", connect)
    monkeypatch.setattr(main, "_docker_sandbox", NoSandbox)
    return reviewer


def sf_eval(*args: str) -> Any:
    return CliRunner().invoke(main.app, ["eval", *args])


GOOD = "review-build-accepts"


def test_it_saves_the_results(model: Reviewer, tmp_path: Path) -> None:
    result = sf_eval(GOOD, "--repeat", "2")
    assert result.exit_code == 0, result.output
    assert "Review   2 of 2 passed" in result.output
    assert "Tokens   30" in result.output
    [saved] = (tmp_path / "sf-evals").iterdir()
    assert json.loads(saved.read_text())["models"]["deep"] == "m-3"


def test_it_fails_and_says_why(model: Reviewer) -> None:
    model.score = 0.2
    result = sf_eval(GOOD)
    assert result.exit_code == 1
    assert "It rejected good work: bad\\u001b[2J" in result.output


def test_it_compares_with_an_earlier_run(model: Reviewer) -> None:
    sf_eval(GOOD, "--save", "good.json")
    model.score = 0.2
    worse = sf_eval(GOOD, "--save", "bad.json", "--compare", "good.json")
    assert worse.exit_code == 1
    assert "worse   review-build-accepts-good-work: 100% -> 0% passed" in worse.output
    same = sf_eval(GOOD, "--save", "same.json", "--compare", "bad.json")
    assert same.exit_code == 0
    assert "1 of 1 cases are the same as before" in same.output


def test_a_run_that_tested_nothing_is_not_a_success(
    model: Reviewer, monkeypatch: pytest.MonkeyPatch
) -> None:
    sf_eval(GOOD, "--save", "good.json")

    def refuse(request: ModelRequest) -> ModelResponse:
        raise ModelFailed("Not signed in")

    monkeypatch.setattr(model, "complete", refuse)
    result = sf_eval(GOOD, "--save", "none.json", "--compare", "good.json")
    assert result.exit_code == 1
    assert "1 runs could not be tested" in result.output


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["nothing-like-this"], "define-clear-request"),
        ([GOOD, "--compare", "missing.json"], "Can't read missing.json"),
        ([GOOD, "--compare", "old.json"], "isn't a result of sf eval"),
        ([GOOD, "--save", "old.json"], "already exists"),
    ],
)
def test_wrong_input_stops_before_any_model_call(
    model: Reviewer, tmp_path: Path, args: list[str], message: str
) -> None:
    (tmp_path / "old.json").write_text("{}")
    result = sf_eval(*args)
    assert result.exit_code == 2
    assert message in result.output
    assert not (tmp_path / "sf-evals").exists()
