"""Verdicts, tries, questions and approvals."""

import pytest
from sf_core.enums import (
    ChoiceArea,
    GateMode,
    HumanAction,
    PolicyProfile,
    Risk,
    Severity,
    Stage,
    Undo,
)
from sf_core.gates import (
    AiReview,
    CheckResult,
    Choice,
    Decision,
    Finding,
    GateSignals,
    HumanResponse,
)
from sf_core.work import StageOutput
from sf_gate_engine import (
    ACCEPTED,
    ExceptionTriggers,
    GateRules,
    approval_status,
    judge,
    next_try,
    question_for_person,
)

RULES = GateRules(
    gate="build",
    mode=GateMode.HUMAN_APPROVAL,
    min_score=0.8,
    approvers=1,
    roles=["maintainer", "architect"],
    separation_of_duties=False,
    max_rework_loops=3,
    same_finding_returns=2,
    ask_first=frozenset({ChoiceArea.STORED_DATA, ChoiceArea.SECURITY}),
    exception_triggers=ExceptionTriggers(),
)
PASSED = CheckResult(name="tests", passed=True)
GOOD = AiReview(reviewer="reviewer", score=0.95)
NOTE = Finding(key="note", message="Small thing", severity=Severity.NON_BLOCKING)
BUG = Finding(key="bug", message="Broken")
QUIET = GateSignals()


def with_rules(**changes: object) -> GateRules:
    return RULES.model_copy(update=changes)


def on_exception(triggers: ExceptionTriggers) -> GateRules:
    return with_rules(mode=GateMode.HUMAN_ON_EXCEPTION, exception_triggers=triggers)


# judge


@pytest.mark.parametrize("mode", list(GateMode))
def test_missing_evidence_is_an_error(mode: GateMode):
    rules = with_rules(mode=mode)
    with pytest.raises(ValueError, match="no check results"):
        judge(rules, [], GOOD, QUIET)
    with pytest.raises(ValueError, match="no AI review"):
        judge(rules, [PASSED], None, QUIET)


@pytest.mark.parametrize("mode", list(GateMode))
def test_failed_check_means_rework(mode: GateMode):
    failed = CheckResult(name="lint", passed=False, findings=[BUG])
    outcome = judge(with_rules(mode=mode), [PASSED, failed], None, QUIET)
    assert (outcome.verdict, outcome.findings) == ("rework", [BUG])


@pytest.mark.parametrize("findings", [[], [NOTE]])
def test_failed_check_always_gives_a_blocking_finding(findings: list[Finding]):
    failed = CheckResult(name="lint", passed=False, findings=findings)
    outcome = judge(RULES, [failed], GOOD, QUIET)
    assert outcome.verdict == "rework"
    assert outcome.findings[-1].key == "check:lint"
    assert outcome.findings[-1].severity is Severity.BLOCKING


def test_blocking_finding_on_a_passed_check_means_rework():
    odd = CheckResult(name="scan", passed=True, findings=[BUG])
    assert judge(RULES, [odd], GOOD, QUIET).verdict == "rework"


@pytest.mark.parametrize("mode", list(GateMode))
def test_ai_review_can_send_work_back(mode: GateMode):
    rules = with_rules(mode=mode)
    blocking = AiReview(reviewer="r", score=1, findings=[BUG, NOTE])
    outcome = judge(rules, [PASSED], blocking, QUIET)
    assert (outcome.verdict, outcome.findings) == ("rework", [BUG, NOTE])

    low = AiReview(reviewer="r", score=0.79, findings=[NOTE])
    outcome = judge(rules, [PASSED], low, QUIET)
    assert outcome.verdict == "rework"
    assert [f.key for f in outcome.findings] == ["note", "ai_review:low_score"]


@pytest.mark.parametrize(
    ("mode", "verdict"),
    [
        (GateMode.HUMAN_APPROVAL, "person"),
        (GateMode.HUMAN_ON_EXCEPTION, "pass"),
        (GateMode.AUTOMATED, "pass"),
    ],
)
def test_good_work_follows_the_mode_and_keeps_notes(mode: GateMode, verdict: str):
    check = CheckResult(name="tests", passed=True, findings=[NOTE])
    review = AiReview(reviewer="r", score=0.8, findings=[NOTE])
    outcome = judge(with_rules(mode=mode), [check], review, QUIET)
    assert (outcome.verdict, outcome.findings) == (verdict, [NOTE, NOTE])


@pytest.mark.parametrize(
    ("triggers", "signals", "reason"),
    [
        (
            ExceptionTriggers(risk_score_gte=Risk.MEDIUM),
            GateSignals(risk=Risk.HIGH),
            "risk is high",
        ),
        (
            ExceptionTriggers(risk_score_gte=Risk.MEDIUM),
            GateSignals(generic_pack=True),
            "risk is medium",
        ),
        (
            ExceptionTriggers(touches=["auth/**"]),
            GateSignals(touched_paths=["docs/a.md", "auth/deep/login.py"]),
            "touches auth/**",
        ),
        (
            ExceptionTriggers(new_dependencies=True),
            GateSignals(detected_areas=[ChoiceArea.NEW_DEPENDENCY]),
            "adds a new dependency",
        ),
        (
            ExceptionTriggers(first_run_of_agent_version=True),
            GateSignals(first_run_of_agent_version=True),
            "first run of this agent version",
        ),
        (
            ExceptionTriggers(generic_pack=True),
            GateSignals(generic_pack=True),
            "uses the generic pack",
        ),
        (ExceptionTriggers(ai_score_lt=0.96), QUIET, "AI review score 0.95 is below 0.96"),
    ],
)
def test_each_trigger_sends_work_to_a_person(
    triggers: ExceptionTriggers, signals: GateSignals, reason: str
):
    outcome = judge(on_exception(triggers), [PASSED], GOOD, signals)
    assert (outcome.verdict, outcome.triggers) == ("person", [reason])


def test_triggers_that_do_not_match_let_work_pass():
    triggers = ExceptionTriggers(
        risk_score_gte=Risk.MEDIUM,
        touches=["auth/**"],
        new_dependencies=True,
        first_run_of_agent_version=True,
        generic_pack=True,
        ai_score_lt=0.9,
    )
    signals = GateSignals(touched_paths=["src/auth.py"], detected_areas=[ChoiceArea.COST])
    outcome = judge(on_exception(triggers), [PASSED], GOOD, signals)
    assert (outcome.verdict, outcome.triggers) == ("pass", [])


@pytest.mark.parametrize("path", ["migrations/1.sql", "app/migrations/1.sql"])
def test_double_star_also_matches_the_top_folder(path: str):
    rules = on_exception(ExceptionTriggers(touches=["**/migrations/**"]))
    assert judge(rules, [PASSED], GOOD, GateSignals(touched_paths=[path])).verdict == "person"


# next_try


def tries(*keys: str) -> list[list[Finding]]:
    """One try per argument; each letter is a finding key."""
    return [[Finding(key=key, message="m") for key in attempt] for attempt in keys]


@pytest.mark.parametrize("attempts", [[], tries("a"), tries("a", "a"), tries("a", "b")])
def test_agent_may_try_again(attempts: list[list[Finding]]):
    verdict = next_try(RULES, attempts)
    assert (verdict.again, verdict.reason) == (True, None)


@pytest.mark.parametrize(
    ("limit", "attempts", "reason"),
    [
        (3, tries("a", "b", "c"), "Out of tries: 3 failed"),
        (9, tries("a", "ab", "a"), "'a' is still there, seen in 3 tries"),
        (9, tries("a", "b", "a", "a"), "'a' was fixed and came back, seen in 3 tries"),
    ],
)
def test_loop_stops_and_says_why(limit: int, attempts: list[list[Finding]], reason: str):
    verdict = next_try(with_rules(max_rework_loops=limit), attempts)
    assert not verdict.again
    assert reason in (verdict.reason or "")


def test_same_key_twice_in_one_try_counts_once():
    assert next_try(with_rules(max_rework_loops=9), tries("aaa", "a")).again


# question_for_person


def decision(question: str, by_person: bool = True, chosen: str = ACCEPTED) -> Decision:
    return Decision(
        work_item_id="w1",
        stage=Stage.BUILD,
        question=question,
        chosen=chosen,
        undo=Undo.HARD,
        decided_by="pat",
        by_person=by_person,
    )


def output(*choices: Choice, question: Choice | None = None) -> StageOutput:
    return StageOutput(agent="builder", choices=list(choices), question=question)


INTERNAL = Choice(question="Helper name?", area=ChoiceArea.INTERNAL)
DATA = Choice(question="Which table?", area=ChoiceArea.STORED_DATA)


def test_agents_own_question_comes_first():
    asked = Choice(question="Which region?")
    assert question_for_person(RULES, output(DATA, question=asked), QUIET, []) == asked


@pytest.mark.parametrize("choice", [DATA, Choice(question="Hm?", area=ChoiceArea.UNCLEAR)])
def test_hard_or_unclear_choice_stops_until_a_person_answers(choice: Choice):
    work = output(INTERNAL, choice)
    assert question_for_person(RULES, work, QUIET, []) == choice
    by_agent = [decision(choice.question, by_person=False)]
    assert question_for_person(RULES, work, QUIET, by_agent) == choice
    assert question_for_person(RULES, work, QUIET, [decision(choice.question)]) is None


def test_choices_outside_ask_first_do_not_stop():
    cost = Choice(question="Bigger box?", area=ChoiceArea.COST)
    signals = GateSignals(detected_areas=[ChoiceArea.COST, ChoiceArea.INTERNAL])
    rules = with_rules(ask_first=RULES.ask_first | {ChoiceArea.INTERNAL})
    assert question_for_person(rules, output(INTERNAL, cost), signals, []) is None


def test_undeclared_hard_to_undo_area_stops_until_a_person_answers():
    mislabelled = output(Choice(question="Rename column?", area=ChoiceArea.INTERNAL))
    signals = GateSignals(detected_areas=[ChoiceArea.STORED_DATA])
    asked = question_for_person(RULES, mislabelled, signals, [])
    assert asked is not None
    assert asked.area is ChoiceArea.STORED_DATA
    assert "did not declare" in asked.question
    answers = [decision(asked.question, by_person=False)]
    assert question_for_person(RULES, mislabelled, signals, answers) == asked
    assert question_for_person(RULES, mislabelled, signals, [decision(asked.question)]) is None


def test_declared_and_answered_area_is_not_asked_again():
    signals = GateSignals(detected_areas=[ChoiceArea.STORED_DATA])
    assert question_for_person(RULES, output(DATA), signals, [decision(DATA.question)]) is None


# approval_status


def approve(user: str, *roles: str, action: HumanAction = HumanAction.APPROVE) -> HumanResponse:
    return HumanResponse(action=action, user_id=user, roles=list(roles or ("maintainer",)))


TEAM, SOLO = PolicyProfile.TEAM, PolicyProfile.SOLO


def test_one_other_person_completes_a_team_gate():
    status = approval_status(RULES, [approve("sam", "other", "architect")], "pat", TEAM)
    assert (status.complete, status.missing, status.self_approved) == (True, [], False)


@pytest.mark.parametrize("profile", [TEAM, SOLO])
@pytest.mark.parametrize(
    "responses",
    [
        [],
        [approve("sam", "viewer")],
        [approve("agent:reviewer")],
        [approve("sam", action=HumanAction.REQUEST_CHANGES)],
    ],
)
def test_responses_that_never_count(profile: PolicyProfile, responses: list[HumanResponse]):
    status = approval_status(RULES, responses, "pat", profile)
    assert not status.complete
    assert status.missing == ["1 more approval(s) from: maintainer, architect"]


def test_same_person_twice_counts_once():
    rules = with_rules(approvers=2)
    assert not approval_status(rules, [approve("sam"), approve("sam")], "pat", TEAM).complete
    assert approval_status(rules, [approve("sam"), approve("kim")], "pat", TEAM).complete


def test_team_requester_alone_never_completes():
    status = approval_status(RULES, [approve("pat")], "pat", TEAM)
    assert status.missing == ["an approval from someone other than the requester"]


def test_team_requester_counts_beside_others_unless_duties_are_separate():
    both = [approve("pat"), approve("sam")]
    assert approval_status(with_rules(approvers=2), both, "pat", TEAM).complete
    separate = with_rules(approvers=2, separation_of_duties=True)
    assert not approval_status(separate, both, "pat", TEAM).complete
    assert approval_status(separate, [*both, approve("kim")], "pat", TEAM).complete


def test_solo_requester_can_approve_and_it_is_marked():
    release = with_rules(approvers=2, separation_of_duties=True)
    status = approval_status(release, [approve("pat")], "pat", SOLO)
    assert (status.complete, status.self_approved) == (True, True)
    assert not approval_status(release, [approve("sam")], "pat", SOLO).self_approved


def test_a_no_does_not_settle_the_question():
    signals = GateSignals(detected_areas=[ChoiceArea.STORED_DATA])
    asked = question_for_person(RULES, output(), signals, [])
    assert asked
    refused = [decision(asked.question, chosen="No. Remove it.")]
    assert question_for_person(RULES, output(), signals, refused) == asked


def test_work_that_ignores_the_answer_is_asked_again():
    data = DATA.model_copy(update={"chosen": "SQLite"})
    ignored = [decision(DATA.question, chosen="DynamoDB")]
    assert question_for_person(RULES, output(data), QUIET, ignored) == data
    followed = data.model_copy(update={"chosen": "DynamoDB"})
    assert question_for_person(RULES, output(followed), QUIET, ignored) is None


def test_accepting_one_change_does_not_accept_another():
    def adds(name: str) -> GateSignals:
        area = ChoiceArea.STORED_DATA
        return GateSignals(detected_areas=[area], area_details={area: [name]})

    asked = question_for_person(RULES, output(), adds("migrations/1.sql"), [])
    assert asked
    assert "migrations/1.sql" in asked.question
    accepted = [decision(asked.question)]
    assert question_for_person(RULES, output(), adds("migrations/1.sql"), accepted) is None
    assert question_for_person(RULES, output(), adds("migrations/2.sql"), accepted)
