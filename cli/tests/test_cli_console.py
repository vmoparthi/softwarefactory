"""Background runs, with a real pipeline and the fake model."""

import socket
import time
from collections.abc import Callable, Iterator
from importlib.resources import files
from pathlib import Path

import pytest
from sf_api.models import Answer, Info, WorkItemDetail
from sf_cli import console, main
from sf_cli.console import LocalConsole
from sf_cli.local import LocalFactory
from sf_core.enums import HumanAction, Stage, WorkItemState
from sf_core.work import WorkItem
from sf_core_sdk.interfaces import Conflict, NotFound
from sf_gate_engine import load_policy
from sf_providers_local.demo import demo_answers
from sf_providers_local.model import FakeModel
from sf_providers_local.sandbox import NoSandbox
from typer.testing import CliRunner

POLICY = load_policy(files("sf_cli").joinpath("solo.yaml").read_text())
INFO = Info(demo=True, models=["fake"])


def create_factory(folder: Path) -> LocalFactory:
    return LocalFactory(folder, FakeModel(demo_answers()), POLICY, NoSandbox())


def broken_factory(folder: Path) -> LocalFactory:
    raise RuntimeError("No space left")


def create_item(request: str) -> WorkItem:
    return main._new_item(request)  # pyright: ignore[reportPrivateUsage]


type Open = Callable[..., LocalConsole]


@pytest.fixture
def open_console(tmp_path: Path) -> Iterator[Open]:
    opened: list[LocalConsole] = []

    def create(
        factory: Callable[[Path], LocalFactory] = create_factory, home: Path = tmp_path
    ) -> LocalConsole:
        opened.append(LocalConsole(home, INFO, create_item, factory))
        return opened[-1]

    yield create
    for each in opened:
        each.close()


def wait(
    subject: LocalConsole, work_item_id: str, until: Callable[[WorkItemDetail], bool]
) -> WorkItemDetail:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        found = subject.get_work_item(work_item_id)
        if until(found):
            return found
        time.sleep(0.05)
    raise AssertionError("It took too long")


def wait_for_review(subject: LocalConsole, work_item_id: str) -> WorkItemDetail:
    return wait(subject, work_item_id, lambda found: found.review is not None)


def approve(found: WorkItemDetail) -> Answer:
    assert found.review is not None
    return Answer(callback_id=found.review.callback_id, action=HumanAction.APPROVE)


def test_a_project_is_built_from_the_browser(open_console: Open) -> None:
    subject = open_console()
    started = subject.start("Count words\nin a text")
    work_item_id = started.item.id
    assert started.item.title == "Count words"

    found = wait_for_review(subject, work_item_id)
    assert found.review is not None
    assert found.summary.needs_you
    assert found.summary.stage is Stage.DEFINE
    assert [a.ref for a in found.artifacts] == found.review.artifact_refs
    changes = Answer(
        callback_id=found.review.callback_id,
        action=HumanAction.REQUEST_CHANGES,
        comment="Use simpler words",
    )
    subject.answer(work_item_id, changes)
    with pytest.raises(Conflict):  # a second click, or a second tab
        subject.answer(work_item_id, changes)

    for stage in (Stage.DEFINE, Stage.DESIGN, Stage.BUILD):
        found = wait_for_review(subject, work_item_id)
        assert found.review is not None
        assert found.review.stage is stage
        subject.answer(work_item_id, approve(found))
    done = wait(subject, work_item_id, lambda found: not found.summary.running)
    assert done.summary.item.state is WorkItemState.DELIVERED
    assert {a.content.type for a in done.artifacts} == {
        "intake.brief",
        "requirements.prd",
        "design.architecture",
        "plan.tasks",
        "code.change",
    }
    assert [f.response.action.value for f in done.feedback] == [
        "request_changes",
        *["approve"] * 3,
    ]
    assert any("Build, try 1" in line for line in done.timeline)
    assert (Path(done.location) / "project").is_dir()


def test_closing_keeps_the_record_and_it_can_start_again(open_console: Open) -> None:
    first = open_console()
    work_item_id = first.start("Count words").item.id
    wait_for_review(first, work_item_id)
    started = time.monotonic()
    first.close()
    assert time.monotonic() - started < 3

    second = open_console()
    found = second.get_work_item(work_item_id)
    assert found.summary.item.state is WorkItemState.BLOCKED
    assert found.error is not None
    assert "closed" in found.error
    second.start_again(work_item_id)
    with pytest.raises(Conflict):
        second.start_again(work_item_id)
    assert wait_for_review(second, work_item_id).error is None


def test_a_failure_is_shown(open_console: Open) -> None:
    subject = open_console(broken_factory)
    work_item_id = subject.start("Count words").item.id
    found = wait(subject, work_item_id, lambda found: found.error is not None)
    assert found.error == "No space left"
    assert found.summary.item.state is WorkItemState.BLOCKED


def test_only_one_console_uses_a_folder(open_console: Open) -> None:
    open_console()
    with pytest.raises(ValueError, match="Another Console"):
        open_console()


def test_there_is_a_limit(open_console: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(console, "MAX_OPEN", 1)
    subject = open_console()
    subject.start("One")
    with pytest.raises(Conflict):
        subject.start("Two")
    assert len(subject.list_work_items()) == 1


@pytest.mark.parametrize("wrong", ["../elsewhere", "missing", ""])
def test_unknown_ids_are_not_found(open_console: Open, wrong: str) -> None:
    subject = open_console()
    with pytest.raises(NotFound):
        subject.get_work_item(wrong)
    with pytest.raises(NotFound):
        subject.start_again(wrong)


def test_a_port_in_use_is_explained(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").touch()
    monkeypatch.setattr(main, "WEB", tmp_path)
    with socket.create_server(("127.0.0.1", 0)) as taken:
        port = str(taken.getsockname()[1])
        result = CliRunner().invoke(main.app, ["console", "--port", port])
    assert result.exit_code == 2
    assert "--port" in result.output


def test_it_says_how_to_build_the_pages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "WEB", tmp_path)
    result = CliRunner().invoke(main.app, ["console", "--folder", str(tmp_path / "home")])
    assert result.exit_code == 2
    assert "npm run build" in result.output
