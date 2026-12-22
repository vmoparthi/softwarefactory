"""The durable pipeline: one execution per Work Item (ADR-0007).

This code is replayed after every wait. So everything that reads, writes, calls a
model or looks at the clock happens inside a step, and ids are derived, not random.
Steps hand on artifact references, not contents, to keep checkpoints small.
"""

from collections.abc import Callable, Mapping
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from aws_durable_execution_sdk_python import (
    CallbackExternalError,
    CallbackTimeoutError,
    DurableContext,
    StepError,
    durable_execution,  # pyright: ignore[reportUnknownVariableType]
)
from aws_durable_execution_sdk_python.config import Duration, StepConfig, WaitForCallbackConfig
from aws_durable_execution_sdk_python.exceptions import UnrecoverableError
from aws_durable_execution_sdk_python.retries import (
    RetryDecision,
    RetryStrategyConfig,
    create_retry_strategy,
)
from aws_durable_execution_sdk_python_otel import OtelPluginConfig, create_otel_plugin_factory
from pydantic import ValidationError
from sf_core.artifacts import CodeChange
from sf_core.base import Model
from sf_core.enums import (
    HumanAction,
    Severity,
    Stage,
    StageRunState,
    Undo,
    WorkItemState,
    WorkItemType,
)
from sf_core.gates import (
    AiReview,
    CheckResult,
    Choice,
    Decision,
    FeedbackRecord,
    Finding,
    GateSignals,
    HumanResponse,
)
from sf_core.work import (
    StageInput,
    StageOutput,
    StageRun,
    WorkItem,
    move_stage_run,
    move_work_item,
)
from sf_core_sdk import telemetry
from sf_core_sdk.interfaces import AlreadyExists, Conflict, ModelFailed
from sf_gate_engine import (
    ACCEPTED,
    GateOutcome,
    GateRules,
    approval_status,
    judge,
    next_try,
    question_for_person,
)

from sf_orchestrator.ports import ReviewKind, ReviewRequest, Services

STAGES = (Stage.DEFINE, Stage.DESIGN, Stage.BUILD)  # Ship comes later (roadmap P2)

_SHORT_RETRY = create_retry_strategy(
    RetryStrategyConfig(max_attempts=3, initial_delay=Duration.from_seconds(2))
)
_LONG_RETRY = create_retry_strategy(  # about a day
    RetryStrategyConfig(
        max_attempts=30,
        initial_delay=Duration.from_seconds(2),
        max_delay=Duration.from_hours(1),
    )
)


def _patient(error: Exception, attempt: int) -> RetryDecision:
    """For saving and asking: an outage shouldn't lose finished work. A wrong value stays wrong."""
    return (
        RetryDecision.no_retry() if isinstance(error, ValueError) else _LONG_RETRY(error, attempt)
    )


def _agent_retry(error: Exception, attempt: int) -> RetryDecision:
    """Repeating a call that can't work only costs time and money."""
    if isinstance(error, ModelFailed):
        return RetryDecision.no_retry()
    return _SHORT_RETRY(error, attempt)


AGENT_STEP = StepConfig(retry_strategy=_agent_retry)
SAVE_STEP = StepConfig(retry_strategy=_patient)
ASK = WaitForCallbackConfig(retry_strategy=_patient)


class StartEvent(Model):
    org_id: str
    work_item_id: str


class Draft(Model):
    """One try by the agents, with artifacts replaced by references."""

    agent: str
    refs: list[str] = []
    choices: list[Choice] = []
    question: Choice | None = None


class StageEnd(Model):
    """How a stage ended: passed, sent back to an earlier stage, or stopped."""

    state: StageRunState
    refs: list[str] = []
    target: Stage | None = None
    findings: list[Finding] = []


def create_handler(services: Services) -> Callable[[Any, Any], Any]:
    def handler(event: Any, context: DurableContext) -> dict[str, Any]:
        return _Pipeline(services, context, StartEvent.model_validate(event)).run()

    if services.tracer_provider is None:
        return durable_execution(handler)
    # One trace per run, also across replays and long waits. Logs keep their own format.
    config = OtelPluginConfig(tracer_provider=services.tracer_provider, enrich_logger=False)
    return durable_execution(handler, plugins=[create_otel_plugin_factory(config)])


class _Pipeline:
    def __init__(self, services: Services, context: DurableContext, start: StartEvent) -> None:
        self.services = services
        self.context = context
        self.start = start
        self.trace_tags = {
            telemetry.ORG: start.org_id,
            telemetry.WORK_ITEM: start.work_item_id,
            telemetry.SESSION: start.work_item_id,
        }
        self.decisions: list[Decision] = []
        self.refs: dict[Stage, list[str]] = {}
        self.last_made: dict[Stage, list[str]] = {}  # also kept when a stage is sent back
        self.visits = 0
        self.asked = 0

    def run(self) -> dict[str, Any]:
        try:
            return {"state": self._run_stages().state.value}
        except UnrecoverableError:  # the durable engine handles these itself
            raise
        except Exception:
            self._move_item(WorkItemState.BLOCKED)  # so people see it; a new run can pick it up
            raise

    def _run_stages(self) -> WorkItem:
        self.item = self._move_item(WorkItemState.IN_PROGRESS)
        self.trace_tags[telemetry.PROJECT] = self.item.project_id
        self.decisions = self.step("decisions", _Decisions, self._load_decisions).decisions
        index = 0
        findings: list[Finding] = []
        while index < len(STAGES):
            stage = STAGES[index]
            self.visits += 1
            now = self.step(f"state:{self.visits}", WorkItem, self.load_item)
            if now.state is WorkItemState.CANCELLED:
                return now
            end = _StageLoop(self, stage, findings).run()
            if end.state is StageRunState.STOPPED:
                return self._move_item(WorkItemState.REJECTED)
            findings = end.findings
            if end.target is not None:
                index = STAGES.index(end.target)
                for later in STAGES[index:]:
                    self.refs.pop(later, None)
            else:
                self.refs[stage] = end.refs
                index += 1
        return self._move_item(WorkItemState.DELIVERED)

    def load_item(self) -> WorkItem:
        return self.services.records.get_work_item(self.start.org_id, self.start.work_item_id)

    def _load_decisions(self) -> "_Decisions":
        """A new run of the same Work Item keeps what people already decided."""
        start = self.start
        found = self.services.records.list_decisions(start.org_id, start.work_item_id)
        return _Decisions(decisions=found)

    def step[T: Model](
        self,
        name: str,
        model: type[T],
        work: Callable[[], T],
        config: StepConfig = SAVE_STEP,
        tags: Mapping[str, telemetry.Value] | None = None,
    ) -> T:
        """Run once, save the result, and give the saved result back on replay."""

        def run(_: object) -> dict[str, Any]:
            telemetry.mark({**self.trace_tags, **(tags or {})})
            return work().model_dump(mode="json")

        saved = self.context.step(run, name, config)
        return model.model_validate(saved)

    def derived_id(self, *parts: object) -> str:
        """The same on every replay, and different for every run."""
        run = self.context.execution_context.durable_execution_arn
        return str(uuid5(NAMESPACE_URL, "/".join(map(str, (run, *parts)))))

    def upstream_refs(self, stage: Stage) -> list[str]:
        earlier = STAGES[: STAGES.index(stage)]
        return [ref for done in earlier for ref in self.refs.get(done, [])]

    def _move_item(self, to: WorkItemState) -> WorkItem:
        def move() -> WorkItem:
            before = self.load_item()
            if before.type is WorkItemType.HOTFIX:
                raise ValueError("Hotfixes start at Build, which needs Ship. Not supported yet.")
            if before.state in (to, WorkItemState.CANCELLED):  # already saved, or no longer wanted
                return before
            if to is WorkItemState.BLOCKED and before.state is not WorkItemState.IN_PROGRESS:
                return before
            after = move_work_item(before, to)
            self.services.records.update_work_item(before, after)
            return after

        return self.step(f"work-item:{to.value}", WorkItem, move)


class _StageLoop:
    """One visit to a stage: work, check, review, and stop for a person."""

    def __init__(self, pipeline: _Pipeline, stage: Stage, findings: list[Finding]) -> None:
        self.p = pipeline
        self.services = pipeline.services
        self.stage = stage
        self.comments = findings  # from people; these go with every try of this stage
        self.findings: list[Finding] = []  # from the last try
        self.was_stuck = False
        self.rules: GateRules = pipeline.services.policy.rules(stage.value)
        self.attempts: list[list[Finding]] = []  # failed tries since a person last stepped in
        self.run_state = StageRun(
            id=pipeline.derived_id("stage-run", pipeline.visits),
            org_id=pipeline.start.org_id,
            work_item_id=pipeline.start.work_item_id,
            stage=stage,
        )

    def run(self) -> StageEnd:
        while True:
            try:
                end = self._one_try()
            except StepError as error:
                self._move(StageRunState.FAILED)
                end = self._stuck(f"A step kept failing: {error}")
            if end is not None:
                self._move(end.state)
                self._save("finish")
                return end
            self.run_state = self.run_state.model_copy(
                update={"attempt": self.run_state.attempt + 1}
            )

    def _one_try(self) -> StageEnd | None:
        """None means: try again."""
        self._move(StageRunState.RUNNING)
        draft = self._step(self._name("work"), Draft, self._work, AGENT_STEP)
        if draft.refs:
            self.p.last_made[self.stage] = draft.refs
        if draft.question is not None:
            signals = GateSignals()  # nothing was made yet, so there is nothing to measure
        else:
            signals = self._step(
                self._name("signals"),
                GateSignals,
                lambda: self.services.team.signals(self._input(), self._output(draft)),
                AGENT_STEP,
            )
        while question := question_for_person(
            self.rules, self._output_without_artifacts(draft), signals, self.p.decisions
        ):
            self._move(StageRunState.ESCALATED)
            end, redo = self._ask_question(question, draft, signals)
            if end is not None or redo:
                return end
            self._move(StageRunState.RUNNING)

        self._move(StageRunState.CHECKING)
        checks = self._step(
            self._name("checks"), _Checks, lambda: self._check(draft), AGENT_STEP
        ).results
        review = None
        if checks and all(check.passed for check in checks):
            self._move(StageRunState.AI_REVIEW)
            review = self._step(
                self._name("review"), AiReview, lambda: self._review(draft), AGENT_STEP
            )
        outcome = self._step(
            self._name("gate"), GateOutcome, lambda: self._judge(checks, review, signals)
        )
        if outcome.verdict == "rework":
            return self._rework(outcome.findings)
        if outcome.verdict == "person":
            self._move(StageRunState.AWAITING_HUMAN)
            decided, end = self._ask_approval(draft, outcome, review, signals)
            if decided:
                return end
        return self._finish(draft)

    # What the agents do. Each of these runs inside a step.

    def _input(self) -> StageInput:
        load = self.services.artifacts.load
        org = self.p.start.org_id
        return StageInput(
            work_item=self.p.item,
            stage=self.stage,
            attempt=self.run_state.attempt,
            upstream=[load(org, ref) for ref in self.p.upstream_refs(self.stage)],
            previous=[load(org, ref) for ref in self.p.last_made.get(self.stage, [])],
            decisions=self.p.decisions,
            findings=[*self.comments, *self.findings],
        )

    def _output(self, draft: Draft) -> StageOutput:
        load = self.services.artifacts.load
        artifacts = [load(self.p.start.org_id, ref) for ref in draft.refs]
        return self._output_without_artifacts(draft).model_copy(update={"artifacts": artifacts})

    @staticmethod
    def _output_without_artifacts(draft: Draft) -> StageOutput:
        return StageOutput(agent=draft.agent, choices=draft.choices, question=draft.question)

    def _work(self) -> Draft:
        self.services.records.put_stage_run(self.run_state)
        output = self.services.team.work(self._input())
        refs = [
            self.services.artifacts.save(
                self.p.start.org_id, self.p.start.work_item_id, self.stage, content
            )
            for content in output.artifacts
        ]
        return Draft(
            agent=output.agent, refs=refs, choices=output.choices, question=output.question
        )

    def _check(self, draft: Draft) -> "_Checks":
        self.services.records.put_stage_run(self.run_state)
        results = self.services.team.check(self._input(), self._output(draft))
        telemetry.mark(
            {
                telemetry.CHECKS_PASSED: sum(result.passed for result in results),
                telemetry.CHECKS_FAILED: [r.name for r in results if not r.passed],
            }
        )
        return _Checks(results=results)

    def _review(self, draft: Draft) -> AiReview:
        self.services.records.put_stage_run(self.run_state)
        review = self.services.team.review(self._input(), self._output(draft))
        telemetry.mark(
            {
                telemetry.REVIEW_SCORE: review.score,
                telemetry.REVIEW_BLOCKING: len(review.blocking),
            }
        )
        return review

    def _judge(
        self, checks: list[CheckResult], review: AiReview | None, signals: GateSignals
    ) -> GateOutcome:
        outcome = judge(self.rules, checks, review, signals)
        telemetry.mark({telemetry.GATE_VERDICT: outcome.verdict})
        return outcome

    # What happens after the checks.

    def _rework(self, findings: list[Finding]) -> StageEnd | None:
        self._move(StageRunState.REWORK)
        self.findings = findings
        self.attempts.append([f for f in findings if f.severity is Severity.BLOCKING])
        verdict = next_try(self.rules, self.attempts)
        if verdict.again:
            return None
        return self._stuck(verdict.reason or "The agents used all their tries.")

    def _finish(self, draft: Draft) -> StageEnd | None:
        if self.stage is Stage.BUILD:
            merged = self._step(self._name("merge"), _Merge, lambda: self._merge(draft), AGENT_STEP)
            if merged.cancelled:
                return StageEnd(state=StageRunState.STOPPED)
            if merged.conflict is not None:
                return self._rework([Finding(key="merge:conflict", message=merged.conflict)])
        return StageEnd(state=StageRunState.PASSED, refs=draft.refs)

    def _merge(self, draft: Draft) -> "_Merge":
        """Merge the exact commit that was checked, reviewed and approved."""
        changes = [a for a in self._output(draft).artifacts if isinstance(a, CodeChange)]
        if len(changes) != 1:
            raise ValueError(f"Build must hand over exactly one change, got {len(changes)}")
        if self.p.load_item().state is WorkItemState.CANCELLED:
            return _Merge(cancelled=True)
        try:
            return _Merge(commit=self.services.workspace.merge(changes[0]))
        except Conflict as conflict:
            return _Merge(conflict=str(conflict) or "The change no longer fits on main.")

    # Where a person comes in.

    def _stuck(self, reason: str) -> StageEnd | None:
        self._move(StageRunState.ESCALATED)
        allowed = [HumanAction.REROUTE, HumanAction.REJECT]
        if not self.was_stuck:  # one more round of tries per stage run, not endless ones
            allowed.insert(0, HumanAction.REQUEST_CHANGES)
        self.was_stuck = True
        response = self._ask(
            ReviewKind.STUCK, reason, allowed, findings=[*self.comments, *self.findings]
        )
        if response.action is HumanAction.REQUEST_CHANGES:
            hint = "; ".join(comment.text for comment in response.comments)
            self._record_decision(Choice(question=reason), hint, response.user_id)
        return self._apply(response)

    def _ask_question(
        self, question: Choice, draft: Draft, signals: GateSignals
    ) -> tuple[StageEnd | None, bool]:
        """Returns (end, redo). Neither means: the person agreed, so keep the draft."""
        # With nothing chosen and nothing made, there is nothing to say yes to.
        can_accept = question.chosen is not None or draft.question is None
        response = self._ask(
            ReviewKind.QUESTION,
            question.question,
            [
                *([HumanAction.APPROVE] if can_accept else []),
                HumanAction.DECIDE,
                HumanAction.REROUTE,
                HumanAction.REJECT,
            ],
            refs=draft.refs,
            question=question,
            choices=draft.choices,
            signals=signals,
        )
        if response.action not in (HumanAction.APPROVE, HumanAction.DECIDE):
            return self._apply(response), True
        accepted = question.chosen or ACCEPTED
        chosen = accepted if response.action is HumanAction.APPROVE else (response.answer or "")
        self._record_decision(question, chosen, response.user_id)
        return None, draft.question is not None or chosen != accepted

    def _record_decision(self, question: Choice, chosen: str, user_id: str) -> None:
        decision_id = self.p.derived_id("decision", self.p.asked)

        def record() -> Decision:
            decision = Decision(
                id=decision_id,
                work_item_id=self.p.start.work_item_id,
                stage=self.stage,
                question=question.question,
                chosen=chosen,
                alternatives=question.alternatives,
                undo=Undo.HARD,
                decided_by=user_id,
                by_person=True,
            )
            _once(lambda: self.services.records.add_decision(self.p.start.org_id, decision))
            return decision

        name = f"decision:{self.p.asked}"
        self.p.decisions = [*self.p.decisions, self._step(name, Decision, record)]

    def _ask_approval(
        self, draft: Draft, outcome: GateOutcome, review: AiReview | None, signals: GateSignals
    ) -> tuple[bool, StageEnd | None]:
        """Returns (decided, end). Not decided means: everyone needed has approved."""
        reason = "Ready for approval"
        if outcome.triggers:
            reason += f" because: {', '.join(outcome.triggers)}"
        approvals: list[HumanResponse] = []
        note = ""
        while True:
            response = self._ask(
                ReviewKind.APPROVAL,
                reason + note,
                [
                    HumanAction.APPROVE,
                    HumanAction.REQUEST_CHANGES,
                    HumanAction.REROUTE,
                    HumanAction.REJECT,
                ],
                refs=draft.refs,
                findings=outcome.findings,
                choices=draft.choices,
                signals=signals,
                ai_score=review.score if review else None,
            )
            if response.action is not HumanAction.APPROVE:
                return True, self._apply(response)
            approvals.append(response)
            status = approval_status(
                self.rules, approvals, self.p.item.requested_by, self.services.profile
            )
            if status.complete:
                return False, None
            note = f". Still needed: {', '.join(status.missing)}"

    def _apply(self, response: HumanResponse) -> StageEnd | None:
        """Turn a person's answer into the next move. A person's answer resets the tries."""
        comments = [
            Finding(
                key=f"person:{self.p.asked}:{number}",
                message=comment.text,
                severity=comment.severity,
                location=comment.location,
            )
            for number, comment in enumerate(response.comments, start=1)
        ]
        if response.action is HumanAction.REJECT:
            return StageEnd(state=StageRunState.STOPPED)
        if response.action is HumanAction.REROUTE:
            return StageEnd(
                state=StageRunState.REROUTED, target=response.target_stage, findings=comments
            )
        if self.run_state.state is StageRunState.AWAITING_HUMAN:
            self._move(StageRunState.REWORK)
        if self.run_state.state is StageRunState.REWORK:
            self.findings = []  # at approval nothing was wrong, so the comments are the whole list
        self.comments = [*self.comments, *comments]
        self.attempts = []
        return None

    def _ask(
        self,
        kind: ReviewKind,
        reason: str,
        allowed: list[HumanAction],
        *,
        refs: list[str] | None = None,
        findings: list[Finding] | None = None,
        question: Choice | None = None,
        choices: list[Choice] | None = None,
        signals: GateSignals | None = None,
        ai_score: float | None = None,
    ) -> HumanResponse:
        """Wait, for free, until someone allowed to answer gives a usable answer."""
        note = ""
        while True:
            self.p.asked += 1
            shown = reason + note

            def submit(callback_id: str, _: object, shown: str = shown) -> None:
                self.services.records.put_stage_run(self.run_state)
                self.services.desk.open(
                    ReviewRequest(
                        callback_id=callback_id,
                        org_id=self.p.start.org_id,
                        work_item_id=self.p.start.work_item_id,
                        stage=self.stage,
                        attempt=self.run_state.attempt,
                        kind=kind,
                        reason=shown,
                        roles=self.rules.roles,
                        allowed=allowed,
                        artifact_refs=refs or [],
                        findings=findings or [],
                        question=question,
                        choices=choices or [],
                        signals=signals,
                        ai_score=ai_score,
                    )
                )

            try:
                answer = self.p.context.wait_for_callback(submit, f"person:{self.p.asked}", ASK)
            except (CallbackExternalError, CallbackTimeoutError):
                note = ". Asked again: no answer arrived"
                continue
            try:
                response = HumanResponse.model_validate_json(answer or "")
            except ValidationError:
                problem = "the answer could not be read"
            else:
                problem = self._problem_with(response, allowed)
                if problem is None:
                    self._record_feedback(response, ai_score)
                    return response
            note = f". Asked again: {problem}"

    def _problem_with(self, response: HumanResponse, allowed: list[HumanAction]) -> str | None:
        if response.user_id.startswith("agent:"):
            return "an agent can't answer for a person"
        if not set(response.roles) & set(self.rules.roles):
            return f"needs one of these roles: {', '.join(self.rules.roles)}"
        if response.action not in allowed:
            return f"'{response.action.value}' is not possible here"
        if response.action is HumanAction.DECIDE and not (response.answer or "").strip():
            return "a decision needs an answer"
        if response.action is HumanAction.REQUEST_CHANGES and not response.comments:
            return "say what should change"
        if response.action is HumanAction.REROUTE:
            earlier = STAGES[: STAGES.index(self.stage)]
            if response.target_stage not in earlier:
                return "you can only send work back to an earlier stage"
        return None

    def _record_feedback(self, response: HumanResponse, ai_score: float | None) -> None:
        record_id = self.p.derived_id("feedback", self.p.asked)

        def record() -> FeedbackRecord:
            telemetry.mark({telemetry.PERSON_ACTION: response.action.value})
            entry = FeedbackRecord(
                id=record_id,
                org_id=self.p.start.org_id,
                project_id=self.p.item.project_id,
                work_item_id=self.p.start.work_item_id,
                stage=self.stage,
                attempt=self.run_state.attempt,
                mode=self.rules.mode,
                response=response,
                self_approved=response.action is HumanAction.APPROVE
                and response.user_id == self.p.item.requested_by,
                ai_score=ai_score,
            )
            _once(lambda: self.services.ledger.append(entry))
            return entry

        self._step(f"feedback:{self.p.asked}", FeedbackRecord, record)

    # Bookkeeping.

    def _step[T: Model](
        self, name: str, model: type[T], work: Callable[[], T], config: StepConfig = SAVE_STEP
    ) -> T:
        tags = {
            telemetry.STAGE: self.stage.value,
            telemetry.ATTEMPT: self.run_state.attempt,
        }
        return self.p.step(name, model, work, config, tags)

    def _name(self, what: str) -> str:
        return f"{self.stage.value}:{self.p.visits}.{self.run_state.attempt}:{what}"

    def _move(self, to: StageRunState) -> None:
        """Checked here, saved by the next step that runs."""
        self.run_state = move_stage_run(self.run_state, to)

    def _save(self, what: str) -> None:
        def save() -> StageRun:
            self.services.records.put_stage_run(self.run_state)
            return self.run_state

        self._step(self._name(what), StageRun, save)


class _Checks(Model):
    results: list[CheckResult]


class _Merge(Model):
    commit: str | None = None
    conflict: str | None = None
    cancelled: bool = False


class _Decisions(Model):
    decisions: list[Decision]


def _once(write: Callable[[], None]) -> None:
    """The id is derived, so 'already there' means an earlier attempt of this step saved it."""
    try:
        write()
    except AlreadyExists:
        return
