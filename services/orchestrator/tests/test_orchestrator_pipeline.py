"""The pipeline with scripted agents, on the real durable execution engine."""

import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from aws_durable_execution_sdk_python_testing.runner import DurableFunctionTestRunner
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sf_core.artifacts import CodeChange, FileContent, IntakeBrief
from sf_core.enums import ChoiceArea, HumanAction, PolicyProfile, Stage, WorkItemState, WorkItemType
from sf_core.gates import (
    AiReview,
    CheckResult,
    Choice,
    Comment,
    Finding,
    GateSignals,
    HumanResponse,
)
from sf_core.work import StageInput, StageOutput, WorkItem, move_work_item
from sf_core_sdk.interfaces import Conflict, ModelFailed
from sf_core_sdk.telemetry import create_tracer_provider
from sf_gate_engine import load_policy
from sf_orchestrator import ReviewKind, ReviewRequest, Services, create_handler
from sf_providers_local.stores import SqliteStore

POLICY = """
org_guardrails:
  fixed_human_approval: [ship.release]
  allowed_modes: {default: [human_approval, human_on_exception]}
gates:
  default:
    mode: human_approval
    ai_review: {required: true, min_score: 0.8}
    human: {approvers: 1, roles: [maintainer]}
    max_rework_loops: 3
    going_in_circles: {same_finding_returns: 2}
    ask_first: [stored_data, public_contract, security, new_dependency, infrastructure, cost]
"""

RUN_SECONDS = 20

Reply = Callable[[ReviewRequest], HumanResponse | bytes]


def person(action: HumanAction, **extra: Any) -> HumanResponse:
    return HumanResponse.model_validate(
        {"action": action, "user_id": "ana", "roles": ["maintainer"], **extra}
    )


def approve(_: ReviewRequest) -> HumanResponse:
    return person(HumanAction.APPROVE)


class ScriptedTeam:
    """Passes everything unless a test says otherwise."""

    def __init__(self) -> None:
        self.inputs: list[StageInput] = []
        self.failing: dict[Stage, list[list[str]]] = {}  # finding keys per try
        self.questions: dict[Stage, list[Choice]] = {}
        self.choices: dict[Stage, list[Choice]] = {}
        self.crashes: dict[Stage, int] = {}
        self.crash: Exception = RuntimeError("model unavailable")
        self.follows_answers = True

    def work(self, given: StageInput) -> StageOutput:
        if self.crashes.get(given.stage, 0) > 0:
            self.crashes[given.stage] -= 1
            raise self.crash
        self.inputs.append(given)
        if questions := self.questions.get(given.stage):
            return StageOutput(agent="agent@1", question=questions.pop(0))
        artifact: IntakeBrief | CodeChange
        if given.stage is Stage.BUILD:
            artifact = CodeChange(
                summary="s",
                tasks=["t-1"],
                stories=["S-1"],
                files=[FileContent(path="a.py", content="")],
                branch="wi/1",
                head_commit=f"commit-{given.attempt}",
            )
        else:
            artifact = IntakeBrief(
                problem=f"{given.stage} {given.attempt}", goals=["g"], project_type="library"
            )
        answers = {d.question: d.chosen for d in given.decisions} if self.follows_answers else {}
        choices = [
            choice.model_copy(update={"chosen": answers.get(choice.question, choice.chosen)})
            for choice in self.choices.get(given.stage, [])
        ]
        return StageOutput(agent="agent@1", artifacts=[artifact], choices=choices)

    def check(self, given: StageInput, output: StageOutput) -> list[CheckResult]:
        planned = self.failing.get(given.stage)
        keys = planned.pop(0) if planned else []
        findings = [Finding(key=key, message=key) for key in keys]
        return [CheckResult(name="check", passed=not keys, findings=findings)]

    def review(self, given: StageInput, output: StageOutput) -> AiReview:
        return AiReview(reviewer="reviewer@1", score=0.9)

    def signals(self, given: StageInput, output: StageOutput) -> GateSignals:
        return GateSignals()

    def tries(self, stage: Stage) -> list[StageInput]:
        return [given for given in self.inputs if given.stage is stage]


class ScriptedWorkspace:
    def __init__(self) -> None:
        self.merged: list[str | None] = []
        self.conflicts = 0

    def commit(self, work_item_id: str, change: CodeChange) -> CodeChange:
        return change

    def run_checks(self, change: CodeChange) -> Sequence[CheckResult]:
        return []

    def merge(self, change: CodeChange) -> str:
        if self.conflicts:
            self.conflicts -= 1
            raise Conflict("main moved")
        self.merged.append(change.head_commit)
        return "merged"


class Factory:
    def __init__(self, folder: Path) -> None:
        self.store = SqliteStore(folder / "factory.db")
        self.team = ScriptedTeam()
        self.workspace = ScriptedWorkspace()
        self.requests: list[ReviewRequest] = []
        self.started = False
        self.desk_outages = 0
        self.policy = POLICY
        self.profile = PolicyProfile.TEAM
        self.spans: SpanExporter = InMemorySpanExporter()
        self.item = WorkItem(
            org_id="org",
            project_id="project",
            type=WorkItemType.FEATURE,
            title="t",
            intent="i",
            requested_by="sam",
        )

    def open(self, request: ReviewRequest) -> None:
        if self.desk_outages:
            self.desk_outages -= 1
            raise RuntimeError("desk is down")
        self.requests.append(request)

    def run(self, *replies: Reply) -> str:
        """Answers the first requests with `replies`, then approves everything."""
        if not self.started:
            self.store.create_work_item(self.item)
            self.started = True
        services = Services(
            records=self.store,
            ledger=self.store,
            artifacts=self.store,
            workspace=self.workspace,
            team=self.team,
            desk=self,
            policy=load_policy(self.policy),
            profile=self.profile,
            tracer_provider=create_tracer_provider(self.spans),
        )
        handler: Any = create_handler(services)
        event = f'{{"org_id": "org", "work_item_id": "{self.item.id}"}}'
        with (
            ThreadPoolExecutor(max_workers=1) as waiter,
            DurableFunctionTestRunner(handler) as runner,
        ):
            answered = len(self.requests)
            earlier = answered
            arn = runner.run_async(input=event, execution_name=f"run-{earlier}")
            finished = waiter.submit(runner.wait_for_result, arn, RUN_SECONDS)
            while not finished.done():
                if len(self.requests) == answered:
                    time.sleep(0.005)
                    continue
                request = self.requests[answered]
                reply = (
                    replies[answered - earlier] if answered - earlier < len(replies) else approve
                )(request)
                body = reply if isinstance(reply, bytes) else reply.model_dump_json().encode()
                runner.send_callback_success(request.callback_id, body)
                answered += 1
            result = finished.result()
        self.error = result.error
        return self.store.get_work_item("org", self.item.id).state.value

    @property
    def kinds(self) -> list[tuple[Stage, ReviewKind]]:
        return [(r.stage, r.kind) for r in self.requests]


@pytest.fixture
def factory(tmp_path: Path) -> Factory:
    return Factory(tmp_path)


A, Q, K = ReviewKind.APPROVAL, ReviewKind.QUESTION, ReviewKind.STUCK


def test_a_person_approves_every_stage(factory: Factory) -> None:
    assert factory.run() == "delivered"
    assert factory.kinds == [(Stage.DEFINE, A), (Stage.DESIGN, A), (Stage.BUILD, A)]
    assert factory.workspace.merged == ["commit-1"]
    assert len(factory.store.for_work_item("org", factory.item.id)) == 3
    states = [run.state for run in factory.store.list_stage_runs("org", factory.item.id)]
    assert states == ["passed"] * 3


def test_replays_do_not_repeat_the_agents_work(factory: Factory) -> None:
    factory.run()
    assert [given.stage for given in factory.team.inputs] == list(Stage)[:3]


def test_later_stages_get_the_approved_artifacts(factory: Factory) -> None:
    factory.run()
    assert len(factory.team.tries(Stage.BUILD)[0].upstream) == 2


def test_failed_checks_go_back_with_the_findings(factory: Factory) -> None:
    factory.team.failing[Stage.BUILD] = [["bug"]]
    assert factory.run() == "delivered"
    first, second = factory.team.tries(Stage.BUILD)
    assert (first.previous, [a.type for a in second.previous]) == ([], ["code.change"])
    assert (first.findings, [f.key for f in second.findings]) == ([], ["bug"])
    assert factory.workspace.merged == ["commit-2"]


def test_three_failed_tries_stop_for_a_person(factory: Factory) -> None:
    factory.team.failing[Stage.DEFINE] = [["a"], ["b"], ["c"]]
    factory.run(lambda _: person(HumanAction.REQUEST_CHANGES, comments=[Comment(text="hint")]))
    assert factory.kinds[0] == (Stage.DEFINE, K)
    assert HumanAction.APPROVE not in factory.requests[0].allowed
    assert [f.message for f in factory.team.tries(Stage.DEFINE)[3].findings] == ["hint", "c"]


def test_requested_changes_reach_the_agent(factory: Factory) -> None:
    factory.run(lambda _: person(HumanAction.REQUEST_CHANGES, comments=[Comment(text="simpler")]))
    assert [f.message for f in factory.team.tries(Stage.DEFINE)[1].findings] == ["simpler"]


def test_reject_stops_the_work_item(factory: Factory) -> None:
    assert factory.run(lambda _: person(HumanAction.REJECT, reason="no")) == "rejected"
    assert factory.workspace.merged == []


def test_reroute_redoes_the_earlier_stage_and_everything_after(factory: Factory) -> None:
    def reroute(_: ReviewRequest) -> HumanResponse:
        return person(
            HumanAction.REROUTE, target_stage=Stage.DEFINE, comments=[Comment(text="wrong goal")]
        )

    assert factory.run(approve, reroute) == "delivered"
    assert [r.stage for r in factory.requests] == ["define", "design", "define", "design", "build"]
    redo = factory.team.tries(Stage.DEFINE)[1]
    assert [f.message for f in redo.findings] == ["wrong goal"]
    assert redo.upstream == []


def test_an_answer_becomes_a_rule_for_later_stages(factory: Factory) -> None:
    factory.team.questions[Stage.DEFINE] = [Choice(question="Which currency?")]
    factory.run(lambda _: person(HumanAction.DECIDE, answer="EUR"))
    assert factory.kinds[0] == (Stage.DEFINE, Q)
    assert HumanAction.APPROVE not in factory.requests[0].allowed
    assert [d.chosen for d in factory.team.tries(Stage.BUILD)[0].decisions] == ["EUR"]


def test_a_hard_to_undo_choice_is_asked_once(factory: Factory) -> None:
    choice = Choice(question="Which database?", chosen="SQLite", area=ChoiceArea.STORED_DATA)
    factory.team.choices[Stage.DESIGN] = [choice]
    factory.run()
    assert factory.kinds == [
        (Stage.DEFINE, A),
        (Stage.DESIGN, Q),
        (Stage.DESIGN, A),
        (Stage.BUILD, A),
    ]
    assert len(factory.team.tries(Stage.DESIGN)) == 1


def test_a_different_answer_redoes_the_work(factory: Factory) -> None:
    choice = Choice(question="Which database?", chosen="SQLite", area=ChoiceArea.STORED_DATA)
    factory.team.choices[Stage.DESIGN] = [choice]
    factory.run(approve, lambda _: person(HumanAction.DECIDE, answer="DynamoDB"))
    assert len(factory.team.tries(Stage.DESIGN)) == 2


@pytest.mark.parametrize(
    "bad",
    [
        b"not json",
        person(HumanAction.APPROVE, roles=["guest"]),
        person(HumanAction.APPROVE, user_id="agent:coder"),
        person(HumanAction.REQUEST_CHANGES),
        person(HumanAction.TAKE_OVER),
        person(HumanAction.REROUTE, target_stage=Stage.BUILD),
    ],
)
def test_an_unusable_answer_is_asked_again(factory: Factory, bad: HumanResponse | bytes) -> None:
    assert factory.run(lambda _: bad) == "delivered"
    assert [r.stage for r in factory.requests] == ["define", "define", "design", "build"]
    assert "Asked again" in factory.requests[1].reason
    assert len(factory.store.for_work_item("org", factory.item.id)) == 3


def test_the_requester_cannot_approve_their_own_work_in_a_team(factory: Factory) -> None:
    factory.run(lambda _: person(HumanAction.APPROVE, user_id="sam"))
    assert [r.stage for r in factory.requests] == ["define", "define", "design", "build"]


def test_working_alone_the_requester_approves_and_it_is_recorded(factory: Factory) -> None:
    factory.profile = PolicyProfile.SOLO

    def self_approve(_: ReviewRequest) -> HumanResponse:
        return person(HumanAction.APPROVE, user_id="sam")

    factory.run(self_approve, self_approve, self_approve)
    records = factory.store.for_work_item("org", factory.item.id)
    assert [record.self_approved for record in records] == [True] * 3


def test_a_merge_conflict_goes_back_to_the_coder_and_is_approved_again(factory: Factory) -> None:
    factory.workspace.conflicts = 1
    assert factory.run() == "delivered"
    assert [r.stage for r in factory.requests] == ["define", "design", "build", "build"]
    assert factory.workspace.merged == ["commit-2"]


def test_a_short_outage_is_retried(factory: Factory) -> None:
    factory.team.crashes[Stage.DEFINE] = 2
    assert factory.run() == "delivered"
    assert factory.kinds[0] == (Stage.DEFINE, A)


def test_a_long_outage_stops_for_a_person(factory: Factory) -> None:
    factory.team.crashes[Stage.DEFINE] = 3
    factory.run(lambda _: person(HumanAction.REQUEST_CHANGES, comments=[Comment(text="again")]))
    assert factory.kinds[0] == (Stage.DEFINE, K)


def test_a_call_that_cannot_work_is_not_repeated(factory: Factory) -> None:
    factory.team.crashes[Stage.DEFINE] = 3
    factory.team.crash = ModelFailed("no access to this model")
    factory.run(lambda _: person(HumanAction.REJECT))
    assert factory.kinds == [(Stage.DEFINE, K)]
    assert "no access to this model" in factory.requests[0].reason
    assert factory.team.crashes[Stage.DEFINE] == 2


def test_a_persons_comments_survive_later_failed_tries(factory: Factory) -> None:
    factory.team.failing[Stage.DEFINE] = [[], ["lint"]]
    comment = Comment(text="must be private")
    factory.run(lambda _: person(HumanAction.REQUEST_CHANGES, comments=[comment]))
    third = factory.team.tries(Stage.DEFINE)[2]
    assert [f.message for f in third.findings] == ["must be private", "lint"]


def test_ignoring_an_answer_stops_for_a_person_again(factory: Factory) -> None:
    factory.team.follows_answers = False
    choice = Choice(question="Which database?", chosen="SQLite", area=ChoiceArea.STORED_DATA)
    factory.team.choices[Stage.DEFINE] = [choice]
    factory.run(lambda _: person(HumanAction.DECIDE, answer="DynamoDB"))
    assert factory.kinds[:3] == [(Stage.DEFINE, Q), (Stage.DEFINE, Q), (Stage.DEFINE, A)]


def test_a_stuck_stage_gets_only_one_more_round(factory: Factory) -> None:
    factory.team.failing[Stage.DEFINE] = [[f"bug-{n}"] for n in range(6)]

    def hint(_: ReviewRequest) -> HumanResponse:
        return person(HumanAction.REQUEST_CHANGES, comments=[Comment(text="hint")])

    assert factory.run(hint, lambda _: person(HumanAction.REJECT)) == "rejected"
    assert [HumanAction.REQUEST_CHANGES in r.allowed for r in factory.requests] == [True, False]
    decisions = factory.store.list_decisions("org", factory.item.id)
    assert [d.chosen for d in decisions] == ["hint"]


def test_a_cancelled_item_is_not_merged(factory: Factory) -> None:
    def cancel_then_approve(_: ReviewRequest) -> HumanResponse:
        now = factory.store.get_work_item("org", factory.item.id)
        factory.store.update_work_item(now, move_work_item(now, WorkItemState.CANCELLED))
        return person(HumanAction.APPROVE)

    assert factory.run(approve, approve, cancel_then_approve) == "cancelled"
    assert factory.workspace.merged == []


def test_an_outage_of_the_review_desk_is_waited_out(factory: Factory) -> None:
    factory.desk_outages = 10
    assert factory.run() == "delivered"


def test_a_failed_run_is_blocked_and_can_run_again(factory: Factory) -> None:
    factory.desk_outages = 30
    choice = Choice(question="Which database?", chosen="SQLite", area=ChoiceArea.STORED_DATA)
    factory.team.choices[Stage.DEFINE] = [choice]
    assert factory.run() == "blocked"
    assert factory.error is not None
    assert factory.run() == "delivered"


def test_a_second_run_keeps_decisions_and_the_whole_ledger(factory: Factory) -> None:
    choice = Choice(question="Which database?", chosen="SQLite", area=ChoiceArea.STORED_DATA)
    factory.team.choices[Stage.DEFINE] = [choice]

    def break_the_desk(_: ReviewRequest) -> HumanResponse:
        factory.desk_outages = 30
        return person(HumanAction.APPROVE)

    assert factory.run(break_the_desk) == "blocked"
    first_run = len(factory.requests)
    assert factory.run() == "delivered"
    assert factory.kinds[first_run:] == [(Stage.DEFINE, A), (Stage.DESIGN, A), (Stage.BUILD, A)]
    assert len(factory.store.for_work_item("org", factory.item.id)) == 4


def test_the_person_sees_what_the_agent_chose_and_what_was_measured(factory: Factory) -> None:
    choice = Choice(question="Delete old rows?", chosen="yes", area=ChoiceArea.INTERNAL)
    factory.team.choices[Stage.DESIGN] = [choice]
    factory.run()
    assert factory.requests[1].choices == [choice]
    assert factory.requests[1].signals is not None


# Traces


def finished_spans(factory: Factory) -> list[ReadableSpan]:
    assert isinstance(factory.spans, InMemorySpanExporter)
    return list(factory.spans.get_finished_spans())


def attempts(factory: Factory, name: str) -> list[ReadableSpan]:
    return [s for s in finished_spans(factory) if s.name.startswith(f"{name} attempt")]


def test_a_run_is_one_trace_and_replays_add_no_steps(factory: Factory) -> None:
    factory.run()
    spans = finished_spans(factory)
    assert len({span.context.trace_id for span in spans if span.context}) == 1
    names = [span.name for span in spans if " attempt " in span.name]
    assert len(names) == len(set(names))
    assert len(attempts(factory, "define:1.1:work")) == 1


def test_steps_carry_the_work_item_stage_and_result(factory: Factory) -> None:
    factory.team.failing[Stage.BUILD] = [["bug"]]
    factory.run()
    (checks,) = attempts(factory, "build:3.1:checks")
    assert checks.attributes
    assert {k: v for k, v in checks.attributes.items() if k.startswith("sf.")} == {
        "sf.org": "org",
        "sf.project": "project",
        "sf.work_item": factory.item.id,
        "sf.stage": "build",
        "sf.attempt": 1,
        "sf.checks.passed": 0,
        "sf.checks.failed": ("check",),
    }
    assert checks.attributes["session.id"] == factory.item.id
    (gate,) = attempts(factory, "build:3.1:gate")
    assert gate.attributes and gate.attributes["sf.gate.verdict"] == "rework"


def test_a_failed_attempt_is_traced_without_its_message(factory: Factory) -> None:
    factory.team.crashes[Stage.DEFINE] = 1
    factory.run()
    failed, retried = attempts(factory, "define:1.1:work")
    assert (failed.status.is_ok, retried.status.is_ok) == (False, True)
    everything = "".join(span.to_json() for span in finished_spans(factory))
    assert "RuntimeError" in everything
    assert "model unavailable" not in everything


class BrokenExporter(SpanExporter):
    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        raise OSError("disk full")


def test_broken_tracing_does_not_stop_the_pipeline(factory: Factory) -> None:
    factory.spans = BrokenExporter()
    assert factory.run() == "delivered"
