"""What the pipeline needs from the outside."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from opentelemetry.sdk.trace import TracerProvider
from sf_core.base import Model, NonEmpty
from sf_core.enums import HumanAction, PolicyProfile, Stage
from sf_core.gates import AiReview, CheckResult, Choice, Finding, GateSignals
from sf_core.work import StageInput, StageOutput
from sf_core_sdk.interfaces import ArtifactStore, LedgerStore, RecordStore, Workspace
from sf_gate_engine import GatePolicy


class Team(Protocol):
    """The agents, checks and reviewer of a stage."""

    def work(self, given: StageInput) -> StageOutput: ...
    def check(self, given: StageInput, output: StageOutput) -> list[CheckResult]: ...
    def review(self, given: StageInput, output: StageOutput) -> AiReview: ...
    def signals(self, given: StageInput, output: StageOutput) -> GateSignals: ...


class ReviewKind(StrEnum):
    APPROVAL = "approval"
    QUESTION = "question"
    STUCK = "stuck"


class ReviewRequest(Model):
    """What a person sees when the pipeline stops for them."""

    callback_id: NonEmpty
    org_id: NonEmpty
    work_item_id: NonEmpty
    stage: Stage
    attempt: int
    kind: ReviewKind
    reason: NonEmpty
    roles: list[str]
    allowed: list[HumanAction]
    artifact_refs: list[str] = []
    findings: list[Finding] = []
    question: Choice | None = None
    choices: list[Choice] = []  # what the agent says it decided, in its own words
    signals: GateSignals | None = None  # what the factory measured
    ai_score: float | None = None


class ReviewDesk(Protocol):
    def open(self, request: ReviewRequest) -> None:
        """Show the request to people. May be called again with the same request."""
        ...


@dataclass(frozen=True)
class Services:
    records: RecordStore
    ledger: LedgerStore
    artifacts: ArtifactStore
    workspace: Workspace
    team: Team
    desk: ReviewDesk
    policy: GatePolicy
    profile: PolicyProfile = PolicyProfile.TEAM
    tracer_provider: TracerProvider | None = None  # no tracing without one
