"""Keeps traces in a file, one span per line."""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from threading import Lock

from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from pydantic import BaseModel


class FileExporter(SpanExporter):
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = Lock()

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        lines = "".join(f"{span.to_json(indent=None)}\n" for span in spans)
        with self._lock, self._path.open("a", encoding="utf-8") as file:
            file.write(lines)
        return SpanExportResult.SUCCESS


class _Context(BaseModel):
    trace_id: str
    span_id: str


class _Status(BaseModel):
    status_code: str


class _Event(BaseModel):
    attributes: dict[str, str] = {}


class SavedSpan(BaseModel):
    """The parts of a saved span that we show."""

    name: str
    context: _Context
    parent_id: str | None
    start_time: datetime
    end_time: datetime
    status: _Status
    attributes: dict[str, str | int | float | bool | list[str]]
    events: list[_Event] = []

    @property
    def seconds(self) -> float:
        return (self.end_time - self.start_time).total_seconds()

    @property
    def failed(self) -> bool:
        return self.status.status_code == "ERROR"

    @property
    def error(self) -> str | None:
        """The type of the error. Messages are never saved."""
        types = (event.attributes.get("exception.type") for event in self.events)
        return next((name for name in types if name), None)


def read_spans(path: Path) -> list[SavedSpan]:
    """In the order they started. Leaves out a last line that is still being written."""
    text = path.read_text(encoding="utf-8")
    lines = text[: text.rfind("\n") + 1].splitlines()
    return sorted(map(SavedSpan.model_validate_json, lines), key=lambda span: span.start_time)
