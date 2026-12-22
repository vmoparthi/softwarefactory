"""Reads a gate policy and works out the rules for each gate."""

import json
from typing import Any, Literal, cast

import yaml
from pydantic import Field, ValidationError, field_validator
from sf_core.base import Model, NonEmpty
from sf_core.enums import ChoiceArea, GateMode, Risk

DEFAULT = "default"
STAGE_GATES = ("define", "design", "build")
HARD_TO_UNDO = frozenset(ChoiceArea) - {ChoiceArea.INTERNAL, ChoiceArea.UNCLEAR}


class PolicyError(ValueError):
    """The policy is invalid or breaks an org guardrail."""


class ExceptionTriggers(Model):
    """In `human_on_exception` mode, any one of these sends the work to a person."""

    risk_score_gte: Risk | None = None
    touches: list[NonEmpty] = []
    new_dependencies: bool = False
    first_run_of_agent_version: bool = False
    generic_pack: bool = False
    ai_score_lt: float | None = Field(default=None, ge=0, le=1)


class GateRules(Model):
    """The final rules for one gate."""

    gate: NonEmpty
    mode: GateMode
    min_score: float
    approvers: int
    roles: list[str]
    separation_of_duties: bool
    max_rework_loops: int
    same_finding_returns: int
    ask_first: frozenset[ChoiceArea]
    exception_triggers: ExceptionTriggers


class AiReviewSettings(Model):
    required: Literal[True] = True
    min_score: float = Field(default=0.8, gt=0, le=1)


class HumanSettings(Model):
    approvers: int = Field(default=1, ge=1)
    roles: list[NonEmpty] = Field(default=[], min_length=1)
    separation_of_duties: bool = False


class CircleSettings(Model):
    same_finding_returns: int = Field(default=2, ge=1)


class GateSettings(Model):
    """One entry under `gates` in the YAML."""

    mode: GateMode = GateMode.HUMAN_APPROVAL
    automated: Literal["required"] = "required"
    ai_review: AiReviewSettings = AiReviewSettings()
    human: HumanSettings = HumanSettings()
    max_rework_loops: int = Field(default=3, ge=1)
    going_in_circles: CircleSettings = CircleSettings()
    ask_first: frozenset[ChoiceArea] = HARD_TO_UNDO
    exception_triggers: ExceptionTriggers = ExceptionTriggers()

    @field_validator("exception_triggers", mode="before")
    @classmethod
    def _join_list(cls, value: object) -> object:
        """The YAML lists triggers one per line. Join them into one mapping."""
        if not isinstance(value, list):
            return value
        joined: dict[str, Any] = {}
        for item in cast(list[object], value):
            if not isinstance(item, dict):
                raise ValueError("each trigger must be written as `name: value`")
            entry = cast(dict[str, Any], item)
            if repeated := joined.keys() & entry.keys():
                raise ValueError(f"trigger listed twice: {', '.join(sorted(repeated))}")
            joined |= entry
        return joined


class OrgGuardrails(Model):
    """Limits set by the org. Without them, only `human_approval` is allowed."""

    fixed_human_approval: list[NonEmpty] = []
    allowed_modes: dict[str, list[GateMode]] = {}


class GatePolicy(Model):
    org_guardrails: OrgGuardrails = OrgGuardrails()
    gates: dict[str, GateSettings]

    def rules(self, gate: str) -> GateRules:
        """The `default` settings with the gate's own settings on top."""
        settings = GateSettings.model_validate(_merge(self._stated(DEFAULT), self._stated(gate)))
        rules = GateRules(
            gate=gate,
            mode=settings.mode,
            min_score=settings.ai_review.min_score,
            approvers=settings.human.approvers,
            roles=settings.human.roles,
            separation_of_duties=settings.human.separation_of_duties,
            max_rework_loops=settings.max_rework_loops,
            same_finding_returns=settings.going_in_circles.same_finding_returns,
            ask_first=settings.ask_first,
            exception_triggers=settings.exception_triggers,
        )
        self._check(rules)
        return rules

    def _stated(self, gate: str) -> dict[str, Any]:
        """Only what the YAML says for this gate, without built-in defaults."""
        settings = self.gates.get(gate)
        return settings.model_dump(exclude_unset=True) if settings else {}

    def _check(self, rules: GateRules) -> None:
        gate, mode = rules.gate, rules.mode
        if not rules.roles:
            raise PolicyError(f"gate '{gate}': human.roles needs at least one role")
        if gate in self.org_guardrails.fixed_human_approval and mode is not GateMode.HUMAN_APPROVAL:
            raise PolicyError(f"gate '{gate}': fixed at human_approval by the org, not {mode}")

        allowed = self.org_guardrails.allowed_modes
        modes = allowed.get(gate, allowed.get(DEFAULT, [GateMode.HUMAN_APPROVAL]))
        if mode not in modes:
            raise PolicyError(f"gate '{gate}': the org does not allow mode {mode}")
        if mode is GateMode.AUTOMATED and gate in STAGE_GATES and gate not in allowed:
            raise PolicyError(f"gate '{gate}': allowed_modes must name this gate to automate it")
        if mode is GateMode.HUMAN_ON_EXCEPTION and not _can_trigger(rules):
            raise PolicyError(
                f"gate '{gate}': human_on_exception needs a trigger, or no person would ever see it"
            )


def load_policy(text: str) -> GatePolicy:
    """Parse and check a policy. Raises PolicyError if anything is wrong."""
    try:
        raw: object = yaml.safe_load(text)
        # Strict JSON mode refuses loose values such as `approvers: "2"`, but reads enum names.
        policy = GatePolicy.model_validate_json(json.dumps(raw), strict=True)
    except ValidationError as error:
        problems = [
            f"{'.'.join(map(str, e['loc'])) or 'policy'}: {e['msg']}" for e in error.errors()
        ]
        raise PolicyError("invalid gate policy: " + "; ".join(problems)) from error
    except (yaml.YAMLError, TypeError, ValueError, RecursionError) as error:
        raise PolicyError(f"can't read the gate policy: {error}") from error

    guardrails = policy.org_guardrails
    named = [DEFAULT, *STAGE_GATES, *policy.gates]
    for gate in dict.fromkeys(
        [*named, *guardrails.fixed_human_approval, *guardrails.allowed_modes]
    ):
        policy.rules(gate)
    return policy


def _merge(base: dict[str, Any], top: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in top.items():
        old = merged.get(key)
        if isinstance(old, dict) and isinstance(value, dict):
            value = _merge(cast(dict[str, Any], old), cast(dict[str, Any], value))
        merged[key] = value
    return merged


def _can_trigger(rules: GateRules) -> bool:
    """True if some trigger can fire. A score below `min_score` is already rework."""
    t = rules.exception_triggers
    return bool(
        t.risk_score_gte
        or t.touches
        or t.new_dependencies
        or t.first_run_of_agent_version
        or t.generic_pack
        or (t.ai_score_lt is not None and t.ai_score_lt > rules.min_score)
    )
