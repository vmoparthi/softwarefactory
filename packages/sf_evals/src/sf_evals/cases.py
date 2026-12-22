"""What a test case is, and how it becomes the input of an agent.

A case belongs to a project in `data/projects`. The project's artifacts are good work: they are
what the agent gets from earlier stages, and what a reviewer should accept.
"""

from collections.abc import Sequence
from importlib.resources import files
from importlib.resources.abc import Traversable
from typing import Any, Self

import yaml
from pydantic import Field, model_validator
from sf_core.artifacts import ArtifactContent
from sf_core.base import Model, NonEmpty
from sf_core.enums import Stage, Undo, WorkItemType
from sf_core.gates import Choice, Decision, Finding
from sf_core.work import StageInput, StageOutput, WorkItem

_MADE_IN = {
    Stage.DEFINE: ("intake.brief", "requirements.prd"),
    Stage.DESIGN: ("design.architecture", "plan.tasks"),
    Stage.BUILD: ("code.change",),
}


class Project(Model):
    title: NonEmpty
    request: NonEmpty
    artifacts: list[ArtifactContent]


class Words(Model):
    """Upper and lower case are the same. "hour" also finds "hours", but "90" doesn't find "190"."""

    any_of: list[NonEmpty] = Field(min_length=1)
    fields: list[NonEmpty] = Field(default=[], description="Names of fields. Empty: all of them")


class Expect(Model):
    """Exact rules only, so the same answer always gets the same result.

    What is searched: the artifacts, the question if the agent should ask one, or the blocking
    findings of a reviewer.
    """

    asks: bool = Field(default=False, description="Ask a person, and don't do the work")
    accepts: bool = Field(default=False, description="Reviewer: accept the work")
    says: list[Words] = []
    never: list[Words] = []
    at_most: dict[str, float] = Field(
        default={}, description="The highest number, or the longest list, allowed for a field"
    )
    hidden_tests: str | None = Field(
        default=None, description="Tests for the code that the agent doesn't see"
    )


class Settled(Model):
    question: NonEmpty
    chosen: NonEmpty
    alternatives: list[str] = []


class Case(Model):
    name: NonEmpty
    why: NonEmpty
    stage: Stage
    review: bool = Field(default=False, description="Test the reviewer, and not the stage's agent")
    project: NonEmpty
    request: str | None = Field(default=None, description="Instead of the project's request")
    replace: list[ArtifactContent] = Field(
        default=[], description="Instead of the project's artifacts of the same types"
    )
    decisions: list[Settled] = []
    findings: list[Finding] = Field(default=[], description="Problems of the previous try")
    previous: list[ArtifactContent] = Field(
        default=[], description="The previous try, where it differs from the project's artifacts"
    )
    choices: list[Choice] = Field(default=[], description="What the agent under review claims")
    expect: Expect = Expect()

    @model_validator(mode="after")
    def _fits_together(self) -> Self:
        if self.review and (self.expect.asks or self.expect.hidden_tests):
            raise ValueError("a reviewer can't ask, and doesn't write code")
        if self.expect.accepts and not self.review:
            raise ValueError("only a reviewer accepts work")
        if self.expect.hidden_tests and self.stage is not Stage.BUILD:
            raise ValueError("only Build has code to test")
        if self.previous and not self.findings:
            raise ValueError("a previous try needs findings")
        return self


class LoadedCase(Model):
    """A case with its project."""

    case: Case
    source: Project

    @property
    def name(self) -> str:
        return self.case.name

    @property
    def _artifacts(self) -> list[ArtifactContent]:
        return _replaced(self.source.artifacts, self.case.replace)

    def given(self, work_item_id: str, rule: str) -> StageInput:
        """What the agent gets. `rule` is added to the request, as in a real run."""
        case = self.case
        stages = list(_MADE_IN)
        before = [kind for s in stages[: stages.index(case.stage)] for kind in _MADE_IN[s]]
        request = (case.request or self.source.request).strip()
        return StageInput(
            work_item=WorkItem(
                id=work_item_id,
                org_id="evals",
                project_id=case.project,
                type=WorkItemType.NEW_PROJECT,
                title=self.source.title,
                intent=f"{request}\n\n{rule}".strip(),
                requested_by="evals",
            ),
            stage=case.stage,
            attempt=2 if case.findings else 1,
            upstream=_pick(self._artifacts, before),
            previous=_replaced(self.good_work(), case.previous) if case.findings else [],
            decisions=[
                Decision(
                    work_item_id=work_item_id,
                    stage=case.stage,
                    undo=Undo.HARD,
                    decided_by="evals",
                    by_person=True,
                    **settled.model_dump(),
                )
                for settled in case.decisions
            ],
            findings=case.findings,
        )

    def good_work(self) -> list[ArtifactContent]:
        """The project's own artifacts for this stage."""
        return _pick(self.source.artifacts, _MADE_IN[self.case.stage])

    def under_review(self) -> StageOutput:
        """The work a reviewer gets."""
        work = _pick(self._artifacts, _MADE_IN[self.case.stage])
        return StageOutput(
            agent=f"{self.case.stage}@evals", artifacts=work, choices=self.case.choices
        )


def load_cases() -> list[LoadedCase]:
    """All cases that come with the factory, in a fixed order."""
    data = files("sf_evals") / "data"
    projects: dict[str, Project] = {}
    loaded: list[LoadedCase] = []
    for group in ("define", "design", "build", "review"):
        for entry in _read(data / f"{group}.yaml"):
            case = Case.model_validate(entry)
            if case.project not in projects:
                source = _read(data / "projects" / f"{case.project}.yaml")
                projects[case.project] = Project.model_validate(source)
            loaded.append(LoadedCase(case=case, source=projects[case.project]))
    return loaded


def _read(file: Traversable) -> Any:
    return yaml.safe_load(file.read_text(encoding="utf-8"))


def _pick(artifacts: Sequence[ArtifactContent], kinds: Sequence[str]) -> list[ArtifactContent]:
    by_type = {artifact.type: artifact for artifact in artifacts}
    return [by_type[kind] for kind in kinds]


def _replaced(
    artifacts: Sequence[ArtifactContent], others: Sequence[ArtifactContent]
) -> list[ArtifactContent]:
    by_type = {artifact.type: artifact for artifact in others}
    return [by_type.get(artifact.type, artifact) for artifact in artifacts]
