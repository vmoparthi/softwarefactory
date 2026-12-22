"""Provider interfaces. Agents and packs only ever talk to these (ADR-0002).

They are synchronous because Lambda durable functions run synchronous steps.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from pydantic import Field
from sf_core.artifacts import ArtifactContent, CodeChange
from sf_core.base import Model, NonEmpty
from sf_core.enums import ModelTier, Stage
from sf_core.gates import CheckResult, Decision, FeedbackRecord
from sf_core.work import StageRun, WorkItem


class AlreadyExists(Exception):
    """A record with this id is already stored."""


class NotFound(Exception):
    """No such record in this organisation."""


class Conflict(Exception):
    """The record changed since it was read, or the gate was already decided."""


class RecordStore(Protocol):
    """Work Items and runs. Every call names the org, so data can't mix."""

    def create_work_item(self, item: WorkItem) -> None: ...
    def get_work_item(self, org_id: str, work_item_id: str) -> WorkItem: ...
    def update_work_item(self, before: WorkItem, after: WorkItem) -> None:
        """Save `after` only if the stored item still equals `before`, else Conflict."""
        ...

    def list_work_items(self, org_id: str, project_id: str) -> list[WorkItem]:
        """Newest first."""
        ...

    def put_stage_run(self, run: StageRun) -> None: ...
    def list_stage_runs(self, org_id: str, work_item_id: str) -> list[StageRun]:
        """In the order they were first stored."""
        ...

    def add_decision(self, org_id: str, decision: Decision) -> None:
        """AlreadyExists if the id is stored."""
        ...

    def list_decisions(self, org_id: str, work_item_id: str) -> list[Decision]: ...


class LedgerStore(Protocol):
    """Append-only on purpose: there is no update and no delete."""

    def append(self, record: FeedbackRecord) -> None:
        """AlreadyExists if the id is stored, even with the same content."""
        ...

    def for_work_item(self, org_id: str, work_item_id: str) -> list[FeedbackRecord]:
        """Oldest first."""
        ...


class ArtifactStore(Protocol):
    """Approved artifacts. Saving again keeps the older version."""

    def save(self, org_id: str, work_item_id: str, stage: Stage, content: ArtifactContent) -> str:
        """Returns a reference that never changes meaning."""
        ...

    def load(self, org_id: str, ref: str) -> ArtifactContent: ...
    def list_refs(self, org_id: str, work_item_id: str) -> list[str]:
        """Oldest first."""
        ...


class Lease(Model):
    name: NonEmpty
    owner: NonEmpty
    token: NonEmpty
    expires_at: datetime


class LockStore(Protocol):
    def acquire(self, name: str, owner: str, ttl: timedelta) -> Lease | None:
        """None if someone else holds it and it hasn't expired."""
        ...

    def release(self, lease: Lease) -> None:
        """Does nothing if the lease was already lost to someone else."""
        ...


class ModelRequest(Model):
    task: NonEmpty = Field(description="Which prompt this is, for example 'define.requirements'")
    tier: ModelTier
    system: NonEmpty
    prompt: NonEmpty
    json_schema: dict[str, object]
    tags: dict[str, str] = {}


class ModelResponse(Model):
    data: dict[str, object]
    model: NonEmpty
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)


class ModelFailed(Exception):
    """The model can't do this, and the same call would fail again. So it isn't retried."""


class ModelProvider(Protocol):
    def complete(self, request: ModelRequest) -> ModelResponse:
        """Tell the model to reply in the format of `json_schema`, and return what it sent.

        The caller checks the reply. ModelFailed if trying again won't help. Other errors are
        retried.
        """
        ...


class SandboxUnavailable(Exception):
    """The sandbox couldn't run at all. This says nothing about the code."""


class SandboxRun(Model):
    """What came out of a test run. Treat it as text from the tested code, not as facts."""

    exit_code: int | None  # None after a timeout
    output: str
    report: str | None  # pytest's JUnit XML, if it is complete


class Sandbox(Protocol):
    """A place to run code that an agent wrote."""

    @property
    def isolated(self) -> bool:
        """False if the code can reach this computer. Then never use it with a real model."""
        ...

    def run_tests(self, code: Path, timeout_seconds: float) -> SandboxRun:
        """Run the tests in the folder `code`, without changing it.

        SandboxUnavailable if they couldn't be started. Never a made-up result.
        """
        ...


class Workspace(Protocol):
    """A Git repo and a place to run its checks."""

    def commit(self, work_item_id: str, change: CodeChange) -> CodeChange:
        """Put the whole change on the Work Item branch, as one commit on top of main.

        A new try replaces the last one, so `change.files` always describes everything
        that would be merged. The commit holds exactly those paths and bytes, or this raises
        ValueError. Returns the change with branch and commit filled in.
        """
        ...

    def run_checks(self, change: CodeChange) -> Sequence[CheckResult]:
        """Check exactly `change.head_commit`.

        The check named "tests" lists each test that ran and passed in its `evidence`.
        """
        ...

    def merge(self, change: CodeChange) -> str:
        """Merge that exact commit to main and return the new commit.

        Conflict if the branch or main moved since the commit was made, because nobody checked
        that combination: commit the change again. Merging the same commit twice returns the
        first merge.
        """
        ...
