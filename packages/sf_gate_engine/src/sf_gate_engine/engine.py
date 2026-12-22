"""Decides what happens at a gate. Pure functions: the same input gives the same answer."""

from collections.abc import Sequence
from fnmatch import fnmatchcase
from typing import Literal

from sf_core.base import Model
from sf_core.enums import ChoiceArea, GateMode, HumanAction, PolicyProfile, Risk, Severity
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

from sf_gate_engine.policy import GateRules

AGENT_PREFIX = "agent:"
ACCEPTED = "Accepted as it is"  # a Decision that agrees with work that named no choice
RISK_ORDER = (Risk.LOW, Risk.MEDIUM, Risk.HIGH)


class GateOutcome(Model):
    verdict: Literal["rework", "person", "pass"]
    findings: list[Finding] = []
    triggers: list[str] = []


class TryVerdict(Model):
    """Whether the agent may try again, and why not."""

    again: bool
    reason: str | None = None


class ApprovalStatus(Model):
    complete: bool
    missing: list[str] = []
    self_approved: bool = False


def judge(
    rules: GateRules, checks: list[CheckResult], review: AiReview | None, signals: GateSignals
) -> GateOutcome:
    """Send the work back, to a person, or on. Missing evidence is an error, never a pass."""
    if not checks:
        raise ValueError(f"gate '{rules.gate}': no check results, so it can't be judged")

    findings = [finding for check in checks for finding in _check_findings(check)]
    if review is None and not _blocking(findings):
        raise ValueError(f"gate '{rules.gate}': checks passed but there is no AI review")
    if review:
        findings += _review_findings(rules, review)
    if review is None or _blocking(findings):
        return GateOutcome(verdict="rework", findings=findings)

    if rules.mode is GateMode.AUTOMATED:
        return GateOutcome(verdict="pass", findings=findings)
    if rules.mode is GateMode.HUMAN_ON_EXCEPTION:
        triggers = _fired_triggers(rules, review, signals)
        verdict = "person" if triggers else "pass"
        return GateOutcome(verdict=verdict, findings=findings, triggers=triggers)
    return GateOutcome(verdict="person", findings=findings)


def next_try(rules: GateRules, attempts: list[list[Finding]]) -> TryVerdict:
    """May the agent try again? `attempts` has the blocking findings of each failed try."""
    tries = [{finding.key for finding in attempt} for attempt in attempts]
    # Ordered by first appearance, so a replay gives the same reason.
    for key in dict.fromkeys(finding.key for attempt in attempts for finding in attempt):
        seen = [number for number, keys in enumerate(tries) if key in keys]
        if len(seen) <= rules.same_finding_returns:
            continue
        came_back = seen[-1] - seen[0] >= len(seen)
        what = "was fixed and came back" if came_back else "is still there"
        reason = f"Going in circles: '{key}' {what}, seen in {len(seen)} tries."
        return TryVerdict(again=False, reason=reason)
    if len(attempts) >= rules.max_rework_loops:
        reason = f"Out of tries: {len(attempts)} failed, the limit is {rules.max_rework_loops}."
        return TryVerdict(again=False, reason=reason)
    return TryVerdict(again=True)


def question_for_person(
    rules: GateRules, output: StageOutput, signals: GateSignals, decisions: list[Decision]
) -> Choice | None:
    """The next question a person must answer before the work goes on, if any.

    An answer settles a question only if the work follows it. After a "no", or when the
    agent chose something else than the person did, the person is asked again.
    """
    if output.question:
        return output.question

    stops = (rules.ask_first | {ChoiceArea.UNCLEAR}) - {ChoiceArea.INTERNAL}
    answers = {d.question: d.chosen for d in decisions if d.by_person}  # the latest one counts
    for choice in output.choices:
        if choice.area in stops and answers.get(choice.question) != (choice.chosen or ACCEPTED):
            return choice

    declared = {choice.area for choice in output.choices}
    for area in signals.detected_areas:
        question = _undeclared_question(rules.gate, area, signals.area_details.get(area, []))
        if area in stops and area not in declared and answers.get(question) != ACCEPTED:
            return Choice(question=question, area=area)
    return None


def approval_status(
    rules: GateRules, responses: list[HumanResponse], requested_by: str, profile: PolicyProfile
) -> ApprovalStatus:
    """Are there enough approvals from the right people? Agents never count."""
    approvers = {
        response.user_id
        for response in responses
        if response.action is HumanAction.APPROVE
        and not response.user_id.startswith(AGENT_PREFIX)
        and not set(rules.roles).isdisjoint(response.roles)
    }
    solo = profile is PolicyProfile.SOLO
    needed = 1 if solo else rules.approvers
    if rules.separation_of_duties and not solo:
        approvers.discard(requested_by)

    missing: list[str] = []
    if (short := needed - len(approvers)) > 0:
        missing.append(f"{short} more approval(s) from: {', '.join(rules.roles)}")
    elif not solo and approvers == {requested_by}:
        missing.append("an approval from someone other than the requester")
    return ApprovalStatus(
        complete=not missing, missing=missing, self_approved=solo and requested_by in approvers
    )


def _blocking(findings: Sequence[Finding]) -> bool:
    return any(finding.severity is Severity.BLOCKING for finding in findings)


def _check_findings(check: CheckResult) -> list[Finding]:
    """The check's findings. A failed check always has at least one blocking finding."""
    if check.passed or _blocking(check.findings):
        return check.findings
    failed = Finding(key=f"check:{check.name}", message=f"Check '{check.name}' failed.")
    return [*check.findings, failed]


def _review_findings(rules: GateRules, review: AiReview) -> list[Finding]:
    """The reviewer's findings. A low score always has at least one blocking finding."""
    if review.score >= rules.min_score or review.blocking:
        return review.findings
    message = f"AI review score {review.score} is below the minimum of {rules.min_score}."
    return [*review.findings, Finding(key="ai_review:low_score", message=message)]


def _fired_triggers(rules: GateRules, review: AiReview, signals: GateSignals) -> list[str]:
    """Plain-word reasons why a person must look."""
    wanted = rules.exception_triggers
    fired: list[str] = []
    if wanted.risk_score_gte:
        # Work done with the generic pack counts as one risk level higher.
        level = RISK_ORDER.index(signals.risk) + signals.generic_pack
        if level >= RISK_ORDER.index(wanted.risk_score_gte):
            risk = RISK_ORDER[min(level, len(RISK_ORDER) - 1)]
            fired.append(f"risk is {risk}")
    fired += [
        f"touches {glob}"
        for glob in wanted.touches
        if any(_matches(path, glob) for path in signals.touched_paths)
    ]
    if wanted.new_dependencies and ChoiceArea.NEW_DEPENDENCY in signals.detected_areas:
        fired.append("adds a new dependency")
    if wanted.first_run_of_agent_version and signals.first_run_of_agent_version:
        fired.append("first run of this agent version")
    if wanted.generic_pack and signals.generic_pack:
        fired.append("uses the generic pack")
    if wanted.ai_score_lt is not None and review.score < wanted.ai_score_lt:
        fired.append(f"AI review score {review.score} is below {wanted.ai_score_lt}")
    return fired


def _matches(path: str, glob: str) -> bool:
    """Glob match where `**/` may also match nothing. When unsure it matches too much."""
    return fnmatchcase(path, glob.replace("**/", "*"))


def _undeclared_question(gate: str, area: ChoiceArea, details: list[str]) -> str:
    """The same text for the same facts, so an answer is found again. New facts, new question."""
    what = area.replace("_", " ")
    if details:
        what += f" ({', '.join(details)})"
    return f"The {gate} work affects {what}, but the agent did not declare it. Is this acceptable?"
