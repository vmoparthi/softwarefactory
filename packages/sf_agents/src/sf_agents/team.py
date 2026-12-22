"""The agents, checks and reviewer for one stage, behind one class."""

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any

from opentelemetry.trace import Span, SpanKind, Tracer, get_tracer
from pydantic import BaseModel, ValidationError
from sf_core.artifacts import (
    ArtifactContent,
    CodeChange,
    DesignArchitecture,
    IntakeBrief,
    PlanTasks,
    RequirementsPrd,
)
from sf_core.enums import ModelTier, Stage
from sf_core.gates import AiReview, CheckResult, Choice, GateSignals
from sf_core.work import StageInput, StageOutput
from sf_core_sdk import telemetry
from sf_core_sdk.interfaces import ModelProvider, ModelRequest, Workspace

from sf_agents import prompts
from sf_agents.checks import check_build, check_define, check_design, find
from sf_agents.context import describe, repair_prompt, review_prompt, work_prompt
from sf_agents.replies import AgentReply, InvalidOutput, ReviewReply
from sf_agents.signals import change_signals


@dataclass(frozen=True)
class _Step:
    task: str
    system: str
    reply: type[AgentReply[Any]]


@dataclass(frozen=True)
class _Crew:
    """Who works on a stage, and with what."""

    agent: str
    tier: ModelTier
    steps: tuple[_Step, ...]
    review_system: str


_CREWS = {
    Stage.DEFINE: _Crew(
        agent="product@1",
        tier=ModelTier.BALANCED,
        steps=(
            _Step("define.brief", prompts.DEFINE_BRIEF, AgentReply[IntakeBrief]),
            _Step("define.requirements", prompts.DEFINE_REQUIREMENTS, AgentReply[RequirementsPrd]),
        ),
        review_system=prompts.REVIEW_DEFINE,
    ),
    Stage.DESIGN: _Crew(
        agent="architect@1",
        tier=ModelTier.DEEP,
        steps=(
            _Step(
                "design.architecture", prompts.DESIGN_ARCHITECTURE, AgentReply[DesignArchitecture]
            ),
            _Step("design.plan", prompts.DESIGN_PLAN, AgentReply[PlanTasks]),
        ),
        review_system=prompts.REVIEW_DESIGN,
    ),
    Stage.BUILD: _Crew(
        agent="coder@1",
        tier=ModelTier.BALANCED,
        steps=(_Step("build.code", prompts.BUILD_CODE, AgentReply[CodeChange]),),
        review_system=prompts.REVIEW_BUILD,
    ),
}


class StageTeam:
    """Does, checks and reviews the work of the Define, Design and Build stages."""

    def __init__(
        self, models: ModelProvider, workspace: Workspace, tracer: Tracer | None = None
    ) -> None:
        self._models = models
        self._workspace = workspace
        self._tracer = tracer or get_tracer(telemetry.SCOPE)

    def work(self, given: StageInput) -> StageOutput:
        """Run the stage's steps in order. A question for a person stops the stage."""
        crew = _crew(given.stage)
        with self._acting(crew.agent, given):
            return self._work(crew, given)

    def _work(self, crew: _Crew, given: StageInput) -> StageOutput:
        artifacts: list[ArtifactContent] = []
        choices: list[Choice] = []
        for step in crew.steps:
            request = _request(
                given, step.task, crew.tier, step.system, work_prompt(given, artifacts), step.reply
            )
            reply = self._ask(request, step.reply)
            choices += reply.choices
            artifact: ArtifactContent | None = reply.artifact
            if reply.question is not None or artifact is None:
                return StageOutput(
                    agent=crew.agent, artifacts=artifacts, choices=choices, question=reply.question
                )
            if isinstance(artifact, CodeChange):
                artifact = self._commit(given, artifact)
            artifacts.append(artifact)
        return StageOutput(agent=crew.agent, artifacts=artifacts, choices=choices)

    def check(self, given: StageInput, output: StageOutput) -> list[CheckResult]:
        """Layer 1: rules without a model. Never empty."""
        match given.stage:
            case Stage.DEFINE:
                return check_define(given, output)
            case Stage.DESIGN:
                return check_design(given, output)
            case Stage.BUILD:
                with self._tracer.start_as_current_span("workspace checks"):
                    return check_build(given, output, self._workspace)
            case Stage.SHIP:
                raise _not_built(given.stage)

    def review(self, given: StageInput, output: StageOutput) -> AiReview:
        """Layer 2: a separate reviewer that sees the work and the agent's claimed choices."""
        request = _request(
            given,
            f"review.{given.stage}",
            ModelTier.DEEP,
            _crew(given.stage).review_system,
            review_prompt(given, output),
            ReviewReply,
        )
        reviewer = f"reviewer.{given.stage}@1"
        with self._acting(reviewer, given):
            reply = self._ask(request, ReviewReply)
        return AiReview(reviewer=reviewer, score=reply.score, findings=reply.findings)

    def signals(self, given: StageInput, output: StageOutput) -> GateSignals:
        """Facts for the gate. Only Build changes files, so other stages have none."""
        _crew(given.stage)
        change = find(output.artifacts, CodeChange) if given.stage is Stage.BUILD else None
        return change_signals(change)

    def _acting(self, agent: str, given: StageInput) -> AbstractContextManager[Span]:
        """One span around everything an agent does. Its model calls are inside."""
        attributes = {
            telemetry.OPERATION: telemetry.INVOKE_AGENT,
            telemetry.AGENT: agent,
            telemetry.SESSION: given.work_item.id,
        }
        name = f"{telemetry.INVOKE_AGENT} {agent}"
        return self._tracer.start_as_current_span(name, attributes=attributes)

    def _commit(self, given: StageInput, change: CodeChange) -> CodeChange:
        """Only the workspace says which commit this is, so drop anything the agent claimed."""
        proposal = change.model_copy(update={"branch": None, "head_commit": None})
        with self._tracer.start_as_current_span("workspace commit"):
            return self._workspace.commit(given.work_item.id, proposal)

    def _ask[R: BaseModel](self, request: ModelRequest, reply_type: type[R]) -> R:
        """Call the model, with one repair call if the reply doesn't match the schema."""
        data = self._complete(request)
        try:
            return reply_type.model_validate(data)
        except ValidationError as error:
            prompt = repair_prompt(request.prompt, data, error)
        data = self._complete(request.model_copy(update={"prompt": prompt}), repair=True)
        try:
            return reply_type.model_validate(data)
        except ValidationError as error:
            # "from None" keeps the rejected values out of logs.
            raise InvalidOutput(f"{request.task}: {'; '.join(describe(error))}") from None

    def _complete(self, request: ModelRequest, repair: bool = False) -> dict[str, object]:
        """One model call, with its size but not its content in the trace."""
        attributes = {
            telemetry.OPERATION: telemetry.CHAT,
            telemetry.SESSION: request.tags["work_item"],
            telemetry.TASK: request.task,
            telemetry.TIER: request.tier.value,
            telemetry.REPAIR: repair,
        }
        name = f"{telemetry.CHAT} {request.task}"
        with self._tracer.start_as_current_span(name, kind=SpanKind.CLIENT, attributes=attributes):
            response = self._models.complete(request)
            telemetry.mark(
                {
                    telemetry.MODEL: response.model,
                    telemetry.INPUT_TOKENS: response.input_tokens,
                    telemetry.OUTPUT_TOKENS: response.output_tokens,
                }
            )
        return response.data


def _crew(stage: Stage) -> _Crew:
    if stage not in _CREWS:
        raise _not_built(stage)
    return _CREWS[stage]


def _not_built(stage: Stage) -> NotImplementedError:
    return NotImplementedError(f"There are no agents for the {stage} stage yet")


def _request(
    given: StageInput,
    task: str,
    tier: ModelTier,
    system: str,
    prompt: str,
    reply_type: type[BaseModel],
) -> ModelRequest:
    item = given.work_item
    return ModelRequest(
        task=task,
        tier=tier,
        system=system,
        prompt=prompt,
        json_schema=reply_type.model_json_schema(),
        tags={
            "org": item.org_id,
            "project": item.project_id,
            "work_item": item.id,
            "stage": given.stage.value,
            "attempt": str(given.attempt),
        },
    )
