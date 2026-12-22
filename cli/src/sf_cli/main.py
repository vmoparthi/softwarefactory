"""The `sf` command."""

import secrets
import shlex
import socket
import tempfile
import time
import unicodedata
from datetime import datetime
from importlib.resources import files
from pathlib import Path
from threading import Thread
from typing import Annotated

import typer
import uvicorn
import yaml
from sf_api.app import create_app
from sf_api.models import Info
from sf_core.artifacts import CodeChange
from sf_core.enums import HumanAction, Stage, WorkItemType
from sf_core.gates import Comment, HumanResponse
from sf_core.work import WorkItem
from sf_core_sdk.interfaces import ModelFailed, ModelProvider, SandboxUnavailable
from sf_evals import CaseResult, Report, run_cases
from sf_gate_engine import load_policy
from sf_orchestrator import ReviewKind, ReviewRequest
from sf_providers_agentcore.observability import CloudWatchExporter, connect_traces
from sf_providers_agentcore.settings import ModelSettings, load_settings
from sf_providers_local.demo import demo_answers
from sf_providers_local.model import FakeModel
from sf_providers_local.sandbox import DockerSandbox, NoSandbox
from sf_providers_local.traces import read_spans
from sf_providers_local.workspace import LocalGitWorkspace

from sf_cli import evals
from sf_cli.console import ORG, LocalConsole
from sf_cli.local import TRACES, LocalFactory
from sf_cli.timeline import timeline

USER = "you"
WEB = Path(__file__).resolve().parents[3] / "console"
SANDBOX_RULE = (
    "Rules for this project: Python only. The tests run without a network, and with only the "
    "Python standard library and pytest installed. So don't use other packages."
)
CloudWatch = Annotated[
    bool,
    typer.Option(
        "--cloudwatch", help="Also show the run in AgentCore Observability. Uses your AWS account."
    ),
]
_HIDDEN = {"Cc", "Cf", "Co", "Cs", "Zl", "Zp"}
app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.callback()
def main() -> None:
    """Software Factory: agents do the work, people approve every stage."""


@app.command()
def demo(
    folder: Annotated[
        Path | None, typer.Option(help="Where to put the project and records. Must be empty.")
    ] = None,
    yes: Annotated[bool, typer.Option("--yes", help="Approve every gate without asking.")] = False,
    docker: Annotated[
        bool, typer.Option("--docker", help="Run the project's tests in a Docker sandbox.")
    ] = False,
    cloudwatch: CloudWatch = False,
) -> None:
    """Build a tiny project with a fake AI model. No accounts, no costs."""
    folder = folder or Path(tempfile.mkdtemp(prefix="sf-demo-"))
    _check_empty(folder)
    policy = load_policy(files("sf_cli").joinpath("solo.yaml").read_text())
    traces = _connect_traces(None) if cloudwatch else None
    sandbox = _docker_sandbox() if docker else NoSandbox()
    factory = LocalFactory(folder, FakeModel(demo_answers()), policy, sandbox, remote_traces=traces)
    item = _demo_item()
    typer.echo(f"Work Item: {item.title}\nThe AI model is fake: its answers are prepared.")
    where = "in a Docker sandbox" if docker else "on this computer, without a sandbox"
    typer.echo(f"The project's tests run {where}.\n")
    _run(factory, item, folder, yes, traces)


@app.command()
def new(
    request: Annotated[str, typer.Argument(help="What to build, in a few sentences.")],
    models: Annotated[
        Path, typer.Option(help="Which AI models to use. See models.example.yaml.")
    ] = Path("models.yaml"),
    folder: Annotated[
        Path, typer.Option(help="Where to put the project and records. Must be empty.")
    ] = Path("sf-project"),
    cloudwatch: CloudWatch = False,
) -> None:
    """Build a small Python project with real AI models. This uses your AWS account."""
    _check_empty(folder)
    if not request.strip():
        typer.echo("Say what to build.", err=True)
        raise typer.Exit(2)
    settings, provider = _connect_models(models)
    traces = _connect_traces(settings.region) if cloudwatch else None
    sandbox = _docker_sandbox()
    policy = load_policy(files("sf_cli").joinpath("solo.yaml").read_text())
    factory = LocalFactory(folder, provider, policy, sandbox, remote_traces=traces)
    item = _new_item(request)
    for tier, choice in settings.models.items():
        typer.echo(f"{tier.value.title()} model: {choice.id}")
    typer.echo("Your request and the code go to these models, at the cost of your AWS account.")
    typer.echo(f"The run stops after {settings.token_limit} tokens.\n")
    _run(factory, item, folder, yes=False, traces=traces)


@app.command()
def console(
    models: Annotated[
        Path | None,
        typer.Option(help="Use real AI models from this file. This uses your AWS account."),
    ] = None,
    folder: Annotated[Path, typer.Option(help="Where to put the projects and records.")] = Path(
        "sf-console"
    ),
    port: Annotated[int, typer.Option(help="The port on this computer.")] = 8700,
    browser: Annotated[bool, typer.Option(help="Open the browser.")] = True,
) -> None:
    """Follow and approve the work in your browser. Runs on this computer only."""
    if not (WEB / "dist" / "index.html").is_file():
        typer.echo(
            f"The web pages aren't built yet. This needs Node.js 22 or newer:\n\n"
            f"  cd {shlex.quote(str(WEB))}\n  npm ci\n  npm run build",
            err=True,
        )
        raise typer.Exit(2)
    try:
        listener = socket.create_server(("127.0.0.1", port))
    except (OSError, OverflowError):
        typer.echo(f"Port {port} can't be used. Choose another one with --port.", err=True)
        raise typer.Exit(2) from None
    policy = load_policy(files("sf_cli").joinpath("solo.yaml").read_text())
    if models is None:
        sandbox = NoSandbox()
        info = Info(demo=True, models=["Fake model with prepared answers"])
        create_item, connect = _demo, lambda: FakeModel(demo_answers())
    else:
        settings, _ = _connect_models(models)  # a wrong setup fails here, not in the first run
        sandbox = _docker_sandbox()
        used = [f"{tier.value}: {choice.id}" for tier, choice in settings.models.items()]
        info = Info(demo=False, models=used)
        # Connected again for every run, so each has its own token limit.
        create_item, connect = _new_item, settings.connect
    try:
        runs = LocalConsole(
            folder,
            info,
            create_item,
            lambda place: LocalFactory(place, connect(), policy, sandbox),
        )
    except ValueError as error:
        typer.echo(safe(str(error)), err=True)
        raise typer.Exit(2) from None
    key = secrets.token_urlsafe(32)
    api = create_app(runs, key, ["127.0.0.1", "localhost"], WEB / "dist")
    server = uvicorn.Server(uvicorn.Config(api, log_level="warning", access_log=False))
    # Browsers never send the part after #, so the key can't end up in a log.
    link = f"http://127.0.0.1:{port}/#key={key}"
    Thread(target=_announce, args=(server, link, folder, browser), daemon=True).start()
    try:
        server.run(sockets=[listener])
    finally:
        runs.close()


def _announce(server: uvicorn.Server, link: str, folder: Path, browser: bool) -> None:
    while not server.started:
        time.sleep(0.05)
    typer.echo(f"Console:  {link}")
    typer.echo("The link holds a key: whoever has it can approve work. It works until you stop.")
    typer.echo(f"Projects: {folder.resolve()}")
    typer.echo("Press Ctrl+C to stop. Work that isn't finished then has to start again.")
    if browser:
        typer.launch(link)


def _demo(_: str) -> WorkItem:
    return _demo_item()


def _demo_item() -> WorkItem:
    return WorkItem(
        org_id=ORG,
        project_id="demo",
        type=WorkItemType.NEW_PROJECT,
        title="Word counter",
        intent="A small Python library that counts the words in a text.",
        requested_by=USER,
    )


def _new_item(request: str) -> WorkItem:
    return WorkItem(
        org_id=ORG,
        project_id="project",
        type=WorkItemType.NEW_PROJECT,
        title=request.strip().splitlines()[0][:80],
        intent=f"{request.strip()}\n\n{SANDBOX_RULE}",
        requested_by=USER,
    )


def _check_empty(folder: Path) -> None:
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        typer.echo(f"{folder} is not empty. Choose another folder.", err=True)
        raise typer.Exit(2)


def _connect_models(path: Path) -> tuple[ModelSettings, ModelProvider]:
    try:
        settings = load_settings(path)
        return settings, settings.connect()
    except (ValueError, ModelFailed) as error:
        typer.echo(safe_lines(str(error)), err=True)
        raise typer.Exit(2) from None


def _connect_traces(region: str | None) -> CloudWatchExporter:
    try:
        return connect_traces(region)
    except ValueError as error:
        typer.echo(safe_lines(str(error)), err=True)
        raise typer.Exit(2) from None


def _run(
    factory: LocalFactory,
    item: WorkItem,
    folder: Path,
    yes: bool,
    traces: CloudWatchExporter | None,
) -> None:
    def answer(request: ReviewRequest) -> HumanResponse:
        _show(factory, request, brief=yes)
        if yes and HumanAction.APPROVE in request.allowed:
            typer.echo("  Approved (--yes)\n")
            return _response(HumanAction.APPROVE, request)
        return _prompt(request)

    try:
        done = factory.run(item, answer)
    except RuntimeError as error:
        typer.echo(safe_lines(str(error)), err=True)
        raise typer.Exit(1) from None
    finally:
        if traces is not None:
            _show_sent(traces, item)
    typer.echo(f"Finished: {done.state.value}")
    typer.echo(f"Project:  {factory.repo}")
    typer.echo(f"Records:  {folder / 'factory.db'}")
    typer.echo(f"Timeline: sf trace {shlex.quote(str(folder))}")


def _show_sent(traces: CloudWatchExporter, item: WorkItem) -> None:
    typer.echo(f"CloudWatch: sent {traces.sent} steps to {traces.region}, session {item.id}")
    if traces.problem is not None:
        typer.echo(f"{traces.lost} steps were not sent. {safe(traces.problem)}", err=True)
        typer.echo(
            "The run isn't affected, and the traces on this computer are complete.", err=True
        )


@app.command()
def trace(
    folder: Annotated[Path, typer.Argument(help="The folder of the run.")],
) -> None:
    """Show what happened in a run: every step, how long it took and the tokens it used."""
    try:
        spans = read_spans(folder / TRACES)
    except (OSError, ValueError):
        typer.echo(f"No readable traces in {folder}.", err=True)
        raise typer.Exit(2) from None
    for line in timeline(spans):
        typer.echo(safe(line))


@app.command("eval")
def evaluate(
    names: Annotated[
        list[str] | None,
        typer.Argument(help="Only cases that start with this, such as: build. Default: all."),
    ] = None,
    models: Annotated[
        Path, typer.Option(help="Which AI models to use. See models.example.yaml.")
    ] = Path("models.yaml"),
    repeat: Annotated[int, typer.Option(min=1, help="Run each case this many times.")] = 1,
    parallel: Annotated[int, typer.Option(min=1, max=16, help="Cases at the same time.")] = 4,
    save: Annotated[
        Path | None, typer.Option(help="Where to save the results. Default: in sf-evals.")
    ] = None,
    compare: Annotated[
        Path | None, typer.Option(help="Earlier results. Then only a case that got worse fails.")
    ] = None,
) -> None:
    """Test the agents on prepared cases with real AI models. This uses your AWS account."""
    save = save or Path("sf-evals") / f"{datetime.now():%Y-%m-%d-%H%M%S}.json"
    try:
        cases = evals.choose(names or [])
        earlier = evals.load_report(compare) if compare else None
        if save.exists():
            raise ValueError(f"{save} already exists. Choose another file.")
    except ValueError as error:
        typer.echo(safe_lines(str(error)), err=True)
        raise typer.Exit(2) from None
    settings, provider = _connect_models(models)
    sandbox = _docker_sandbox()
    used = {tier.value: choice.id for tier, choice in settings.models.items()}
    for tier, model in used.items():
        typer.echo(f"{tier.title()} model: {model}")
    typer.echo(f"{len(cases) * repeat} runs, at the cost of your AWS account.")
    typer.echo(f"They stop after {settings.token_limit} tokens together.\n")

    results: list[CaseResult] = []
    try:
        for result in run_cases(
            cases,
            lambda _: provider,
            lambda folder: LocalGitWorkspace(folder, sandbox),
            SANDBOX_RULE,
            repeat,
            parallel,
        ):
            results.append(result)
            for line in evals.describe(result):
                typer.echo(safe(line))
    finally:  # what is finished was paid for, so keep it after Ctrl+C too
        report = Report(models=used, results=results)
        save.parent.mkdir(parents=True, exist_ok=True)
        save.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        typer.echo("")
        for line in evals.summary(results):
            typer.echo(line)
        typer.echo(f"Results  {save}")
    ok = evals.all_passed(results)
    if earlier:
        typer.echo("")
        lines, worse = evals.differences(earlier, report)
        ok = not worse and evals.all_tested(results)
        for line in lines:
            typer.echo(safe(line))
    if not ok:
        raise typer.Exit(1)


def _docker_sandbox() -> DockerSandbox:
    typer.echo("Preparing the sandbox. The first time, this downloads Python.")
    sandbox = DockerSandbox()
    try:
        sandbox.prepare()
    except SandboxUnavailable as error:
        typer.echo(f"{safe(str(error))}\nInstall or start Docker, then try again.", err=True)
        raise typer.Exit(1) from None
    return sandbox


def _show(factory: LocalFactory, request: ReviewRequest, brief: bool) -> None:
    """Everything the person approves. Nothing is cut silently, and agent text can't style it."""
    title = {
        ReviewKind.APPROVAL: "needs your approval",
        ReviewKind.QUESTION: "has a question",
        ReviewKind.STUCK: "is stuck",
    }[request.kind]
    typer.secho(f"{request.stage.value.title()} {title} (try {request.attempt})", bold=True)
    typer.echo(f"  {safe(request.reason)}")
    if request.ai_score is not None:
        typer.echo(f"  AI reviewer: {request.ai_score:.2f}")
    if request.signals and request.signals.detected_areas:
        _show_block("Touches", {k.value: v for k, v in request.signals.area_details.items()})
    for ref in request.artifact_refs:
        content = factory.store.load(request.org_id, ref)
        if isinstance(content, CodeChange):
            _show_code(content, brief)
        else:
            data = content.model_dump(mode="json", exclude={"type", "schema_version"})
            _show_block(content.type, data)
    if request.question:
        _show_block("Question", request.question.model_dump(mode="json"))
    if request.choices:
        _show_block("Choices the agent made", [c.model_dump(mode="json") for c in request.choices])
    for finding in request.findings:
        typer.echo(f"  - [{finding.severity.value}] {safe(finding.message)}")


def _show_code(change: CodeChange, brief: bool) -> None:
    _show_block(change.type, change.model_dump(mode="json", exclude={"files"}))
    for file in change.files:
        typer.echo(f"  File {safe(file.path)} ({len(file.content.splitlines())} lines)")
        if not brief:
            _show_lines(file.content)


def _show_block(title: str, data: object) -> None:
    typer.echo(f"  {title}")
    _show_lines(yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100))


def _show_lines(text: str) -> None:
    """The bar marks text that comes from an agent, so it can't pass for ours."""
    for line in text.splitlines():
        typer.echo(f"  | {safe(line)}")


def safe(text: str) -> str:
    """Control and invisible characters, shown as codes. They could clear or fake the screen."""
    return "".join(
        c if c == "\t" or unicodedata.category(c) not in _HIDDEN else f"\\u{ord(c):04x}"
        for c in text
    )


def safe_lines(text: str) -> str:
    return "\n".join(safe(line) for line in text.splitlines())


def _prompt(request: ReviewRequest) -> HumanResponse:
    can_go_back = bool(_earlier(request.stage))
    options = [a.value for a in request.allowed if a is not HumanAction.REROUTE or can_go_back]
    return _response(HumanAction(_choose("Your answer", options)), request)


def _response(action: HumanAction, request: ReviewRequest) -> HumanResponse:
    comments: list[Comment] = []
    target: Stage | None = None
    answer: str | None = None
    if action is HumanAction.REROUTE:
        target = Stage(_choose("Back to which stage", _earlier(request.stage)))
    if action in (HumanAction.REQUEST_CHANGES, HumanAction.REROUTE):
        comments = [Comment(text=typer.prompt("  What should change"))]
    if action is HumanAction.DECIDE:
        answer = typer.prompt("  Your answer")
    return HumanResponse(
        action=action,
        user_id=USER,
        roles=request.roles,  # working alone, you hold every role
        comments=comments,
        target_stage=target,
        answer=answer,
    )


def _earlier(stage: Stage) -> list[str]:
    stages = [known.value for known in Stage]
    return stages[: stages.index(stage.value)]


def _choose(question: str, options: list[str]) -> str:
    while True:
        chosen: str = typer.prompt(f"  {question} ({' / '.join(options)})").strip().lower()
        if chosen in options:
            return chosen
        typer.echo("  Please type one of the options.")
