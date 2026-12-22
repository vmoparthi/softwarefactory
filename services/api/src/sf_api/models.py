"""What the API sends and accepts, and what it needs from a factory."""

from typing import Annotated, Protocol, Self

from pydantic import Field, StringConstraints, model_validator
from sf_core.artifacts import ArtifactContent
from sf_core.base import Model, NonEmpty
from sf_core.enums import HumanAction, Stage
from sf_core.gates import FeedbackRecord
from sf_core.work import StageRun, WorkItem
from sf_orchestrator import ReviewRequest


class Info(Model):
    demo: bool = Field(description="A fake AI model with prepared answers. It builds one project")
    models: list[str] = Field(description="The AI models that do the work")


class WorkItemSummary(Model):
    item: WorkItem
    stage: Stage | None = Field(description="Where it is now, or where it ended")
    needs_you: bool
    running: bool


class StoredArtifact(Model):
    ref: str
    content: ArtifactContent


class WorkItemDetail(Model):
    summary: WorkItemSummary
    stage_runs: list[StageRun]
    artifacts: list[StoredArtifact] = Field(
        description="The newest of each type, and everything that `review` is about"
    )
    review: ReviewRequest | None
    feedback: list[FeedbackRecord]
    timeline: list[str]
    location: str = Field(description="Where the project and its records are")
    error: str | None


class NewWorkItem(Model):
    request: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)
    ]


class Answer(Model):
    """What a person decided. `callback_id` says which review they were looking at."""

    callback_id: NonEmpty
    action: HumanAction
    comment: str = Field(default="", max_length=20_000)
    target_stage: Stage | None = None
    decision: str = Field(default="", max_length=20_000)

    @model_validator(mode="after")
    def _complete(self) -> Self:
        needs_comment = self.action in (HumanAction.REQUEST_CHANGES, HumanAction.REROUTE)
        if needs_comment and not self.comment.strip():
            raise ValueError("say what should change")
        if self.action is HumanAction.REROUTE and self.target_stage is None:
            raise ValueError("say which stage it goes back to")
        if self.action is HumanAction.DECIDE and not self.decision.strip():
            raise ValueError("a decision needs an answer")
        return self


class Factory(Protocol):
    """Runs Work Items. NotFound for an unknown id, Conflict if it can't be done now."""

    def info(self) -> Info: ...
    def list_work_items(self) -> list[WorkItemSummary]:
        """Newest first."""
        ...

    def get_work_item(self, work_item_id: str) -> WorkItemDetail: ...
    def start(self, request: str) -> WorkItemSummary: ...
    def start_again(self, work_item_id: str) -> WorkItemSummary:
        """Only for one that is blocked. It begins at the first stage."""
        ...

    def answer(self, work_item_id: str, answer: Answer) -> None:
        """Conflict if that review was already answered."""
        ...
