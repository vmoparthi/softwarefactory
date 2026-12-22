"""Work Items, stage runs and their allowed state changes."""

from datetime import datetime

from pydantic import Field

from sf_core.artifacts import ArtifactContent
from sf_core.base import Model, NonEmpty, new_id, now
from sf_core.enums import Stage, StageRunState, WorkItemState, WorkItemType
from sf_core.gates import Choice, Decision, Finding


class WorkItem(Model):
    id: str = Field(default_factory=new_id)
    org_id: NonEmpty
    project_id: NonEmpty
    type: WorkItemType
    title: NonEmpty
    intent: NonEmpty
    requested_by: NonEmpty
    state: WorkItemState = WorkItemState.READY
    created_at: datetime = Field(default_factory=now)


class StageRun(Model):
    id: str = Field(default_factory=new_id)
    org_id: NonEmpty
    work_item_id: NonEmpty
    stage: Stage
    attempt: int = Field(default=1, ge=1)
    state: StageRunState = StageRunState.PENDING


class StageInput(Model):
    """Everything an agent gets for one try."""

    work_item: WorkItem
    stage: Stage
    attempt: int = Field(ge=1)
    upstream: list[ArtifactContent] = []
    previous: list[ArtifactContent] = []  # what the last try made, when this one must fix it
    decisions: list[Decision] = []
    findings: list[Finding] = []


class StageOutput(Model):
    """What an agent returns: artifacts, or a question for a person."""

    agent: NonEmpty
    artifacts: list[ArtifactContent] = []
    choices: list[Choice] = []
    question: Choice | None = None


W, S = WorkItemState, StageRunState

WORK_ITEM_TRANSITIONS: dict[WorkItemState, frozenset[WorkItemState]] = {
    W.DRAFT: frozenset({W.READY, W.CANCELLED}),
    W.READY: frozenset({W.IN_PROGRESS, W.CANCELLED}),
    W.IN_PROGRESS: frozenset({W.BLOCKED, W.DELIVERED, W.REJECTED, W.CANCELLED}),
    W.BLOCKED: frozenset({W.IN_PROGRESS, W.REJECTED, W.CANCELLED}),
    W.DELIVERED: frozenset(),
    W.REJECTED: frozenset(),
    W.CANCELLED: frozenset(),
}

STAGE_RUN_TRANSITIONS: dict[StageRunState, frozenset[StageRunState]] = {
    S.PENDING: frozenset({S.RUNNING}),
    S.RUNNING: frozenset({S.CHECKING, S.FAILED, S.ESCALATED}),
    S.FAILED: frozenset({S.RUNNING, S.ESCALATED}),
    S.CHECKING: frozenset({S.AI_REVIEW, S.REWORK, S.FAILED}),
    S.AI_REVIEW: frozenset({S.AWAITING_HUMAN, S.PASSED, S.REWORK, S.FAILED}),
    S.AWAITING_HUMAN: frozenset({S.PASSED, S.REWORK, S.REROUTED, S.STOPPED, S.ESCALATED, S.FAILED}),
    S.REWORK: frozenset({S.RUNNING, S.ESCALATED}),
    S.ESCALATED: frozenset({S.RUNNING, S.AWAITING_HUMAN, S.REROUTED, S.STOPPED, S.FAILED}),
    S.PASSED: frozenset(),
    S.REROUTED: frozenset(),
    S.STOPPED: frozenset(),
}


class InvalidTransition(ValueError):
    """A state change the design doesn't allow."""


def move_work_item(item: WorkItem, to: WorkItemState) -> WorkItem:
    if to not in WORK_ITEM_TRANSITIONS[item.state]:
        raise InvalidTransition(f"Work Item can't go from {item.state} to {to}")
    return item.model_copy(update={"state": to})


def move_stage_run(run: StageRun, to: StageRunState) -> StageRun:
    if to not in STAGE_RUN_TRANSITIONS[run.state]:
        raise InvalidTransition(f"Stage run can't go from {run.state} to {to}")
    return run.model_copy(update={"state": to})
