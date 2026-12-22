import pytest
from pydantic import ValidationError
from sf_core.artifacts import IntakeBrief, artifact_adapter
from sf_core.enums import Stage, StageRunState, WorkItemState, WorkItemType
from sf_core.work import (
    STAGE_RUN_TRANSITIONS,
    WORK_ITEM_TRANSITIONS,
    InvalidTransition,
    StageRun,
    WorkItem,
    move_stage_run,
    move_work_item,
)

ITEM = WorkItem(
    org_id="o", project_id="p", type=WorkItemType.BUG, title="t", intent="i", requested_by="u"
)


def test_every_state_has_rules() -> None:
    assert set(WORK_ITEM_TRANSITIONS) == set(WorkItemState)
    assert set(STAGE_RUN_TRANSITIONS) == set(StageRunState)


def test_allowed_move_returns_a_new_item() -> None:
    moved = move_work_item(ITEM, WorkItemState.IN_PROGRESS)
    assert (ITEM.state, moved.state) == (WorkItemState.READY, WorkItemState.IN_PROGRESS)


def test_skipping_the_gate_is_not_allowed() -> None:
    with pytest.raises(InvalidTransition):
        move_work_item(ITEM, WorkItemState.DELIVERED)
    run = StageRun(org_id="o", work_item_id="w", stage=Stage.BUILD, state=StageRunState.CHECKING)
    with pytest.raises(InvalidTransition):
        move_stage_run(run, StageRunState.PASSED)


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        IntakeBrief.model_validate(
            {"problem": "p", "goals": ["g"], "project_type": "api", "surprise": 1}
        )


def test_artifacts_round_trip_by_type() -> None:
    brief = IntakeBrief(problem="p", goals=["g"], project_type="api")
    assert artifact_adapter.validate_json(brief.model_dump_json()) == brief
