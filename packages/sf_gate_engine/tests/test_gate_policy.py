"""Loading a policy, merging settings and holding the org guardrails."""

from pathlib import Path

import pytest
from sf_core.enums import ChoiceArea, GateMode, Risk
from sf_gate_engine import PolicyError, load_policy

DEFAULT_POLICY = Path(__file__).parents[3] / "policies" / "gates" / "default.yaml"

GUARDRAILS = """
org_guardrails:
  fixed_human_approval: [ship.release]
  allowed_modes:
    default: [human_approval, human_on_exception]
    docs_update: [human_approval, automated]
gates:
  default:
    human: { roles: [maintainer] }
"""


def test_default_policy_loads_with_a_person_at_every_gate():
    policy = load_policy(DEFAULT_POLICY.read_text())
    for gate in ("define", "design", "build", "ship.release", "infra.risky"):
        assert gate in policy.gates
        assert policy.rules(gate).mode is GateMode.HUMAN_APPROVAL
    release = policy.rules("ship.release")
    assert (release.approvers, release.separation_of_duties) == (2, True)
    assert policy.rules("design").roles == ["architect"]


def test_gate_only_states_what_differs():
    policy = load_policy("""
gates:
  default:
    ai_review: { min_score: 0.7 }
    human: { approvers: 2, roles: [maintainer], separation_of_duties: true }
    max_rework_loops: 5
    going_in_circles: { same_finding_returns: 1 }
    ask_first: [security]
  design:
    human: { roles: [architect] }
""")
    rules = policy.rules("design")
    assert rules.gate == "design"
    assert rules.roles == ["architect"]
    assert (rules.approvers, rules.separation_of_duties) == (2, True)
    assert (rules.min_score, rules.max_rework_loops, rules.same_finding_returns) == (0.7, 5, 1)
    assert rules.ask_first == {ChoiceArea.SECURITY}
    assert policy.rules("unnamed").roles == ["maintainer"]


def test_built_in_defaults_are_strict():
    rules = load_policy("gates: { default: { human: { roles: [dev] } } }").rules("build")
    assert rules.mode is GateMode.HUMAN_APPROVAL
    assert rules.min_score == 0.8
    assert rules.ask_first == set(ChoiceArea) - {ChoiceArea.INTERNAL, ChoiceArea.UNCLEAR}


def test_triggers_are_read_as_a_list_and_merged():
    policy = load_policy(
        GUARDRAILS
        + """
    exception_triggers:
      - risk_score_gte: medium
      - touches: [auth/**]
  build:
    mode: human_on_exception
    exception_triggers:
      - ai_score_lt: 0.9
      - generic_pack: true
"""
    )
    triggers = policy.rules("build").exception_triggers
    assert triggers.risk_score_gte is Risk.MEDIUM
    assert triggers.touches == ["auth/**"]
    assert triggers.ai_score_lt == 0.9
    assert triggers.generic_pack


@pytest.mark.parametrize(
    ("gate", "message"),
    [
        ("ship.release: { mode: automated }", "fixed at human_approval"),
        (
            "ship.release: { mode: human_on_exception, exception_triggers: [generic_pack: true] }",
            "fixed at human_approval",
        ),
        ("other: { mode: automated }", "does not allow mode automated"),
        ("build: { mode: automated }", "does not allow mode automated"),
        ("docs_update: { mode: human_on_exception }", "does not allow mode human_on_exception"),
        ("build: { mode: human_on_exception }", "needs a trigger"),
        (
            "build: { mode: human_on_exception, exception_triggers: [ai_score_lt: 0.5] }",
            "needs a trigger",
        ),
        ("build: { ai_review: { required: false } }", "gates.build.ai_review.required"),
        ("build: { ai_review: { min_score: 0 } }", "min_score"),
        ("build: { automated: off }", "gates.build.automated"),
        ("build: { automated: optional }", "gates.build.automated"),
        ("build: { human: { approvers: 0 } }", "approvers"),
        ('build: { human: { approvers: "1" } }', "approvers"),
        ("build: { human: { roles: [] } }", "roles"),
        ("build: { human: { roles: [''] } }", "roles"),
        ("build: { max_rework_loops: 0 }", "max_rework_loops"),
        ("build: { mode: yolo }", "gates.build.mode"),
        ("build: { skip_checks: true }", "gates.build.skip_checks"),
        ("build: { exception_triggers: [made_up: true] }", "made_up"),
        ("build: { exception_triggers: [generic_pack] }", "name: value"),
        (
            "build: { exception_triggers: [{touches: [a/**]}, {touches: [b/**]}] }",
            "listed twice: touches",
        ),
    ],
)
def test_bad_gate_is_refused(gate: str, message: str):
    with pytest.raises(PolicyError, match=message):
        load_policy(f"{GUARDRAILS}  {gate}\n")


def test_loose_default_cannot_loosen_a_fixed_gate_that_is_not_mentioned():
    with pytest.raises(PolicyError, match=r"'ship\.release': fixed"):
        load_policy("""
org_guardrails:
  fixed_human_approval: [ship.release]
  allowed_modes: { default: [human_approval, human_on_exception] }
gates:
  default:
    mode: human_on_exception
    human: { roles: [maintainer] }
    exception_triggers: [generic_pack: true]
""")


def test_stage_gate_is_automated_only_when_the_org_names_it():
    text = """
org_guardrails:
  allowed_modes: { default: [human_approval, automated]%s }
gates:
  default: { human: { roles: [maintainer] } }
  build: { mode: automated }
  docs_update: { mode: automated }
"""
    with pytest.raises(PolicyError, match="must name this gate"):
        load_policy(text % "")
    policy = load_policy(text % ", build: [automated]")
    assert policy.rules("build").mode is GateMode.AUTOMATED
    assert policy.rules("docs_update").mode is GateMode.AUTOMATED


def test_without_guardrails_only_human_approval_is_allowed():
    with pytest.raises(PolicyError, match="does not allow"):
        load_policy("gates: { default: { mode: automated, human: { roles: [dev] } } }")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "just text",
        "gates: [",
        "gates: 2026-01-01",
        "gates: &a { default: *a }",
        "gates: {}",
        "gates: { default: {} }",
        "surprise: 1\ngates: { default: { human: { roles: [dev] } } }",
        "gates: !!python/object/apply:os.getcwd []",
    ],
)
def test_unreadable_or_incomplete_policy_is_refused(text: str):
    with pytest.raises(PolicyError):
        load_policy(text)
