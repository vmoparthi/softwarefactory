"""`sf new`, with prepared answers in place of a real model and Docker."""

from collections.abc import Callable
from pathlib import Path

import pytest
from sf_cli import main
from sf_core_sdk.interfaces import ModelProvider
from sf_providers_agentcore.observability import CloudWatchExporter
from sf_providers_agentcore.settings import ModelSettings, load_settings
from sf_providers_local.demo import demo_answers
from sf_providers_local.model import FakeModel
from sf_providers_local.sandbox import NoSandbox
from typer.testing import CliRunner

GOOD = """
provider: bedrock
region: us-east-1
models: {fast: vendor-a.one, balanced: vendor-b.two, deep: {id: vendor-c.three}}
"""

type Run = Callable[..., tuple[int, str]]


@pytest.fixture
def run(tmp_path: Path) -> Run:
    def invoke(
        request: str = "Count words", settings: str = GOOD, answers: str = ""
    ) -> tuple[int, str]:
        (tmp_path / "models.yaml").write_text(settings)
        options = ["--models", str(tmp_path / "models.yaml"), "--folder", str(tmp_path / "out")]
        result = CliRunner().invoke(main.app, ["new", request, *options], input=answers)
        return result.exit_code, result.output

    return invoke


def test_it_builds_with_the_chosen_models(run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    model = FakeModel(demo_answers())

    def connect(_: ModelSettings) -> ModelProvider:
        return model

    monkeypatch.setattr(ModelSettings, "connect", connect)
    monkeypatch.setattr(main, "_docker_sandbox", NoSandbox)
    code, output = run(answers="approve\n" * 3)
    assert code == 0, output
    assert "Deep model: vendor-c.three" in output
    assert "The run stops after 1000000 tokens" in output
    assert "Finished: delivered" in output
    assert all("Count words" in request.prompt for request in model.requests)
    assert all("standard library and pytest" in request.prompt for request in model.requests)


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        ("provider: bedrock\nmodels: {fast: a.b}", "choose a model for: deep, balanced"),
        (GOOD.replace("bedrock", "other"), "provider"),
        (GOOD + "token_limit: 0", "token_limit"),
        (GOOD + "api_key: x", "api_key"),
        ("models: [", "isn't valid YAML"),
        ("", "has problems"),
    ],
)
def test_wrong_settings_are_explained(
    run: Run, tmp_path: Path, settings: str, message: str
) -> None:
    code, output = run(settings=settings)
    assert code == 2
    assert message in output
    assert not (tmp_path / "out").exists()


def test_the_example_file_is_valid() -> None:
    load_settings(Path(__file__).parents[2] / "models.example.yaml")


def test_cloudwatch_uses_the_region_of_the_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    regions: list[str | None] = []

    def connect(region: str | None) -> CloudWatchExporter:
        regions.append(region)
        raise ValueError("stop here")

    def models(_: ModelSettings) -> ModelProvider:
        return FakeModel(demo_answers())

    monkeypatch.setattr(main, "connect_traces", connect)
    monkeypatch.setattr(ModelSettings, "connect", models)
    (tmp_path / "models.yaml").write_text(GOOD)
    options = ["--models", str(tmp_path / "models.yaml"), "--folder", str(tmp_path / "out")]
    result = CliRunner().invoke(main.app, ["new", "Count words", *options, "--cloudwatch"])
    assert (result.exit_code, regions) == (2, ["us-east-1"])


def test_an_empty_request_is_refused(run: Run) -> None:
    assert "Say what to build" in run(" ")[1]
