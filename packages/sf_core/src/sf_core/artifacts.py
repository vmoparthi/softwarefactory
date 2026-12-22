"""Artifact schemas for Define, Design and Build (design doc 07, section 4)."""

from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from sf_core.base import Model, NonEmpty


class OpenQuestion(Model):
    question: NonEmpty
    answer: str | None = None
    answered_by: str | None = None


class IntakeBrief(Model):
    type: Literal["intake.brief"] = "intake.brief"
    schema_version: Literal[1] = 1
    problem: NonEmpty
    goals: list[NonEmpty] = Field(min_length=1)
    non_goals: list[str] = []
    users: list[str] = []
    project_type: Literal["web_app", "api", "worker", "library", "cli", "data_pipeline", "other"]
    open_questions: list[OpenQuestion] = []


class AcceptanceCriterion(Model):
    id: NonEmpty
    given: NonEmpty
    when: NonEmpty
    then: NonEmpty


class Story(Model):
    id: NonEmpty
    as_a: NonEmpty
    i_want: NonEmpty
    so_that: NonEmpty
    priority: Literal["must", "should", "could"]
    acceptance_criteria: list[AcceptanceCriterion]


class QualityGoal(Model):
    category: Literal[
        "performance", "availability", "security", "privacy", "accessibility", "cost", "other"
    ]
    requirement: NonEmpty
    measure: str


class RequirementsPrd(Model):
    type: Literal["requirements.prd"] = "requirements.prd"
    schema_version: Literal[1] = 1
    summary: NonEmpty
    stories: list[Story] = Field(min_length=1)
    non_functional: list[QualityGoal] = []
    out_of_scope: list[str] = []
    assumptions: list[str] = []


class Component(Model):
    id: NonEmpty
    name: NonEmpty
    responsibility: NonEmpty
    technology: NonEmpty


class StoryCoverage(Model):
    story: NonEmpty
    components: list[NonEmpty] = Field(min_length=1)


class Risk(Model):
    risk: NonEmpty
    mitigation: NonEmpty


class DesignArchitecture(Model):
    type: Literal["design.architecture"] = "design.architecture"
    schema_version: Literal[1] = 1
    context: NonEmpty
    components: list[Component] = Field(min_length=1)
    story_coverage: list[StoryCoverage]
    risks: list[Risk] = []
    monthly_cost_usd: float = Field(ge=0)


class PlanTask(Model):
    id: NonEmpty
    title: NonEmpty
    stories: list[NonEmpty] = Field(min_length=1)
    depends_on: list[str] = []
    touches: list[NonEmpty] = Field(min_length=1)


class PlanTasks(Model):
    type: Literal["plan.tasks"] = "plan.tasks"
    schema_version: Literal[1] = 1
    tasks: list[PlanTask] = Field(min_length=1)


class FileContent(Model):
    path: NonEmpty
    content: str


class NewDependency(Model):
    name: NonEmpty
    version: NonEmpty
    licence: NonEmpty


class CodeChange(Model):
    """What a coder agent proposes. The workspace turns it into a commit."""

    type: Literal["code.change"] = "code.change"
    schema_version: Literal[1] = 1
    summary: NonEmpty
    tasks: list[NonEmpty] = Field(min_length=1)
    stories: list[NonEmpty] = Field(min_length=1)
    files: list[FileContent] = Field(min_length=1)
    new_dependencies: list[NewDependency] = []
    branch: str | None = None
    head_commit: str | None = None


ArtifactContent = Annotated[
    IntakeBrief | RequirementsPrd | DesignArchitecture | PlanTasks | CodeChange,
    Field(discriminator="type"),
]

artifact_adapter: TypeAdapter[ArtifactContent] = TypeAdapter(ArtifactContent)
