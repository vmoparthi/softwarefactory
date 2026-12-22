"""The demo from start to end, with a real Git repo and the fake model."""

import subprocess
from importlib.resources import files
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sf_cli import main
from sf_cli.local import LocalFactory
from sf_cli.main import app, safe
from sf_core_sdk.interfaces import ModelRequest, ModelResponse
from sf_gate_engine import load_policy
from sf_providers_agentcore.observability import CloudWatchExporter
from sf_providers_local.sandbox import NoSandbox
from typer.testing import CliRunner


def log(folder: Path) -> list[str]:
    command = ["git", "log", "--first-parent", "--format=%s", "main"]
    done = subprocess.run(command, cwd=folder, capture_output=True, text=True, check=True)
    return done.stdout.splitlines()


def test_demo_delivers_a_merged_project(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["demo", "--yes", "--folder", str(tmp_path / "demo")])
    assert result.exit_code == 0, result.output
    assert "Finished: delivered" in result.output
    commits = log(tmp_path / "demo" / "project")
    assert len(commits) == 2
    assert commits[0].startswith("Merge wi/")


def test_a_person_can_ask_for_changes_and_go_back(tmp_path: Path) -> None:
    answers = [
        "request_changes",
        "use simpler words",
        "approve",  # define
        "reroute",
        "define",
        "wrong goal",
        "nonsense",
        "approve",  # define again
        "approve",  # design
        "approve",  # build
    ]
    result = CliRunner().invoke(
        app, ["demo", "--folder", str(tmp_path / "demo")], input="\n".join(answers) + "\n"
    )
    assert result.exit_code == 0, result.output
    assert "Finished: delivered" in result.output
    assert result.output.count("Define needs your approval") == 3


def test_reject_merges_nothing(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["demo", "--folder", str(tmp_path / "demo")], input="reject\n")
    assert "Finished: rejected" in result.output
    assert log(tmp_path / "demo" / "project") == ["Initial commit"]


def test_a_folder_with_files_is_refused(tmp_path: Path) -> None:
    (tmp_path / "mine.txt").write_text("keep")
    result = CliRunner().invoke(app, ["demo", "--yes", "--folder", str(tmp_path)])
    assert result.exit_code == 2
    assert [path.name for path in tmp_path.iterdir()] == ["mine.txt"]


def test_the_person_sees_all_the_code_before_approving(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        app, ["demo", "--folder", str(tmp_path / "demo")], input="approve\n" * 3
    )
    assert "File word_count/counter.py" in result.output
    assert "  | def count_words(text: str) -> int:" in result.output


def test_agent_text_cannot_control_the_terminal() -> None:
    assert safe("\x1b[2JAI reviewer: 1.00\u202e") == "\\u001b[2JAI reviewer: 1.00\\u202e"
    assert safe("a\nb") == "a\\u000ab"


def test_trace_shows_every_step_of_the_run(tmp_path: Path) -> None:
    folder = str(tmp_path / "demo")
    answers = "request_changes\nPRIVATE COMMENT\n" + "approve\n" * 3
    demo = CliRunner().invoke(app, ["demo", "--folder", folder], input=answers)
    assert "Finished: delivered" in demo.output

    shown = CliRunner().invoke(app, ["trace", folder])
    assert shown.exit_code == 0, shown.output
    heads = [line for line in shown.output.splitlines() if ", try " in line]
    assert heads == ["Define, try 1", "Define, try 2", "Design, try 1", "Build, try 1"]
    assert shown.output.count("Trace ") == 1
    assert shown.output.count("  person ") == 4
    assert "request_changes" in shown.output
    assert "work          " in shown.output
    assert shown.output.count("2 model calls (") == 3  # Define twice, Design once
    assert "11 model calls (" in shown.output

    saved = (tmp_path / "demo" / "traces.jsonl").read_text()
    for private in ("PRIVATE COMMENT", "Word counter", "count_words", "counter.py", str(tmp_path)):
        assert private not in saved


def test_trace_without_a_run_says_so(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["trace", str(tmp_path)])
    assert result.exit_code == 2
    assert "No readable traces" in result.output


def test_docker_is_needed_for_the_docker_option(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    result = CliRunner().invoke(app, ["demo", "--docker", "--folder", str(tmp_path / "demo")])
    assert result.exit_code == 1
    assert "Docker isn't installed" in result.output
    assert not (tmp_path / "demo").exists()


class CloudWatch:
    """Stands in for the network."""

    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.body = b"" if status == 200 else b"no permission"
        self.bodies: list[bytes] = []

    def send(self, request: Any) -> Any:
        self.bodies.append(request.body)
        return SimpleNamespace(status_code=self.status, content=self.body)


def exporter(http: CloudWatch) -> CloudWatchExporter:
    keys = SimpleNamespace(access_key="test", secret_key="test", token=None)  # noqa: S106
    credentials = SimpleNamespace(get_frozen_credentials=lambda: keys)
    return CloudWatchExporter(credentials, "us-east-1", http)


def demo_with(http: CloudWatch, folder: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[int, str]:
    traces = exporter(http)

    def connect(region: str | None) -> CloudWatchExporter:
        return traces

    monkeypatch.setattr(main, "connect_traces", connect)
    result = CliRunner().invoke(app, ["demo", "--yes", "--cloudwatch", "--folder", str(folder)])
    return result.exit_code, result.output


def test_the_same_traces_go_to_cloudwatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    http = CloudWatch()
    code, output = demo_with(http, tmp_path / "demo", monkeypatch)
    assert code == 0, output
    saved = (tmp_path / "demo" / "traces.jsonl").read_text().splitlines()
    assert f"sent {len(saved)} steps to us-east-1" in output
    sent = b"".join(http.bodies)
    assert b"invoke_agent coder@1" in sent
    for private in (b"Word counter", b"count_words", b"counter.py", str(tmp_path).encode()):
        assert private not in sent


def test_a_run_finishes_when_cloudwatch_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, output = demo_with(CloudWatch(403), tmp_path / "demo", monkeypatch)
    assert code == 0, output
    assert "Finished: delivered" in output
    assert "were not sent. CloudWatch answered 403: no permission" in output


def test_cloudwatch_is_only_used_when_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def connect(region: str | None) -> CloudWatchExporter:
        raise ValueError("Can't send traces to CloudWatch: not signed in to AWS")

    monkeypatch.setattr(main, "connect_traces", connect)
    options = ["demo", "--yes", "--folder", str(tmp_path / "demo")]
    refused = CliRunner().invoke(app, [*options, "--cloudwatch"])
    assert refused.exit_code == 2
    assert "not signed in to AWS" in refused.output
    assert not (tmp_path / "demo").exists()
    assert CliRunner().invoke(app, options).exit_code == 0


def test_a_real_model_is_refused_without_a_sandbox(tmp_path: Path) -> None:
    class RealModel:
        def complete(self, request: ModelRequest) -> ModelResponse:
            raise NotImplementedError

    policy = load_policy(files("sf_cli").joinpath("solo.yaml").read_text())
    with pytest.raises(ValueError, match="needs a sandbox"):
        LocalFactory(tmp_path / "demo", RealModel(), policy, NoSandbox())
