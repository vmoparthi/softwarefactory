"""Results and decisions at a gate."""

from datetime import datetime

from pydantic import Field

from sf_core.base import Model, NonEmpty, new_id, now
from sf_core.enums import ChoiceArea, GateMode, HumanAction, Risk, Severity, Stage, Undo


class Finding(Model):
    """A problem. `key` stays the same when the same problem comes back."""

    key: NonEmpty
    message: NonEmpty
    severity: Severity = Severity.BLOCKING
    location: str | None = None
    suggested_fix: str | None = None


class CheckResult(Model):
    name: NonEmpty
    passed: bool
    findings: list[Finding] = []
    evidence: list[str] = []  # what really ran and passed, for example test names


class AiReview(Model):
    reviewer: NonEmpty
    score: float = Field(ge=0, le=1)
    findings: list[Finding] = []

    @property
    def blocking(self) -> list[Finding]:
        return [f for f in self.findings if f.severity is Severity.BLOCKING]


class GateSignals(Model):
    """Facts about the work, measured by the factory and not claimed by the agent."""

    touched_paths: list[str] = []
    detected_areas: list[ChoiceArea] = []
    area_details: dict[ChoiceArea, list[str]] = {}  # the paths or packages behind each area
    risk: Risk = Risk.LOW
    generic_pack: bool = False
    first_run_of_agent_version: bool = False


class Choice(Model):
    """A choice an agent made or needs a person to make."""

    question: NonEmpty
    chosen: str | None = None
    alternatives: list[str] = []
    area: ChoiceArea = ChoiceArea.UNCLEAR


class Decision(Model):
    """An answer that every later try must follow."""

    id: str = Field(default_factory=new_id)
    work_item_id: NonEmpty
    stage: Stage
    question: NonEmpty
    chosen: NonEmpty
    alternatives: list[str] = []
    undo: Undo
    decided_by: NonEmpty
    by_person: bool


class Comment(Model):
    text: NonEmpty
    location: str | None = None
    severity: Severity = Severity.BLOCKING


class HumanResponse(Model):
    """What a person sends back when the pipeline waits for them."""

    action: HumanAction
    user_id: NonEmpty
    roles: list[str] = []
    comments: list[Comment] = []
    reason: str | None = None
    target_stage: Stage | None = None
    answer: str | None = None


class FeedbackRecord(Model):
    """One entry in the Feedback Ledger. Never edited."""

    id: str = Field(default_factory=new_id)
    org_id: NonEmpty
    project_id: NonEmpty
    work_item_id: NonEmpty
    stage: Stage
    attempt: int = Field(ge=1)
    mode: GateMode
    response: HumanResponse
    self_approved: bool = False
    ai_score: float | None = None
    decision_id: str | None = None
    created_at: datetime = Field(default_factory=now)
