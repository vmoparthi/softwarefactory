"""The HTTP side: who gets in, and what the errors look like."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sf_api.app import create_app
from sf_api.models import Answer, Info, WorkItemDetail, WorkItemSummary
from sf_api.openapi import describe
from sf_core_sdk.interfaces import Conflict, NotFound

KEY = "test-key"
OPENAPI = Path(__file__).parents[3] / "console" / "openapi.json"


class Factory:
    def __init__(self) -> None:
        self.answers: list[Answer] = []

    def info(self) -> Info:
        return Info(demo=True, models=["fake"])

    def list_work_items(self) -> list[WorkItemSummary]:
        return []

    def get_work_item(self, work_item_id: str) -> WorkItemDetail:
        raise NotFound("There is no such Work Item")

    def start(self, request: str) -> WorkItemSummary:
        raise Conflict("Too many")

    def start_again(self, work_item_id: str) -> WorkItemSummary:
        raise NotFound("There is no such Work Item")

    def answer(self, work_item_id: str, answer: Answer) -> None:
        self.answers.append(answer)


@pytest.fixture
def factory() -> Factory:
    return Factory()


@pytest.fixture
def client(factory: Factory, tmp_path: Path) -> TestClient:
    (tmp_path / "index.html").write_text("<p>Console</p>")
    app = create_app(factory, KEY, ["127.0.0.1"], tmp_path)
    return TestClient(
        app, base_url="http://127.0.0.1:8700", headers={"Authorization": f"Bearer {KEY}"}
    )


@pytest.mark.parametrize("header", ["", "Bearer wrong", "Basic test-key", "Bearer kéy"])
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/info"),
        ("GET", "/api/work-items"),
        ("GET", "/api/work-items/x"),
        ("POST", "/api/work-items"),
        ("POST", "/api/work-items/x/answer"),
        ("POST", "/api/work-items/x/start-again"),
    ],
)
def test_nothing_works_without_the_key(
    client: TestClient, method: str, path: str, header: str
) -> None:
    reply = client.request(method, path, headers={b"Authorization": header.encode()}, json={})
    assert reply.status_code == 401


def test_every_route_is_in_the_test_above() -> None:
    paths: dict[str, Any] = json.loads(describe())["paths"]
    assert sum(len(methods) for methods in paths.values()) == 6


def test_another_host_name_is_refused(client: TestClient) -> None:
    assert client.get("/api/info", headers={"Host": "evil.example"}).status_code == 400
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400


def test_the_page_needs_no_key_and_may_only_load_its_own_files(client: TestClient) -> None:
    reply = client.get("/", headers={"Authorization": ""})
    assert "Console" in reply.text
    policy = reply.headers["Content-Security-Policy"]
    assert "default-src 'none'" in policy
    assert "unsafe" not in policy


def test_errors_say_what_is_wrong(client: TestClient) -> None:
    missing = client.get("/api/work-items/x")
    assert (missing.status_code, missing.json()) == (404, {"detail": "There is no such Work Item"})
    busy = client.post("/api/work-items", json={"request": "Something"})
    assert (busy.status_code, busy.json()) == (409, {"detail": "Too many"})
    assert client.post("/api/work-items", json={"request": "  "}).status_code == 422


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        ({"action": "approve"}, 204),
        ({"action": "request_changes"}, 422),
        ({"action": "request_changes", "comment": "  "}, 422),
        ({"action": "request_changes", "comment": "Shorter"}, 204),
        ({"action": "reroute", "comment": "Wrong goal"}, 422),
        ({"action": "reroute", "comment": "Wrong goal", "target_stage": "define"}, 204),
        ({"action": "decide"}, 422),
        ({"action": "decide", "decision": "Use SQLite"}, 204),
        ({"action": "approve", "user_id": "someone"}, 422),
    ],
)
def test_answers_must_be_complete(
    client: TestClient, factory: Factory, answer: dict[str, str], status: int
) -> None:
    reply = client.post("/api/work-items/x/answer", json={"callback_id": "c-1", **answer})
    assert reply.status_code == status
    assert len(factory.answers) == (status == 204)


def test_the_console_uses_the_current_api() -> None:
    """If this fails, run `npm run api` in the `console` folder."""
    assert OPENAPI.read_text() == describe()
