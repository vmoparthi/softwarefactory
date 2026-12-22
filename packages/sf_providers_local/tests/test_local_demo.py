import re
from fnmatch import fnmatch
from graphlib import TopologicalSorter
from pathlib import Path

from pydantic import TypeAdapter
from sf_core.artifacts import (
    CodeChange,
    DesignArchitecture,
    IntakeBrief,
    PlanTasks,
    RequirementsPrd,
)
from sf_core.enums import ChoiceArea
from sf_core.gates import AiReview, Choice
from sf_core_sdk.interfaces import Workspace
from sf_providers_local.demo import demo_answers
from sf_providers_local.sandbox import NoSandbox
from sf_providers_local.workspace import LocalGitWorkspace


def artifact[T: (IntakeBrief, RequirementsPrd, DesignArchitecture, PlanTasks, CodeChange)](
    task: str, model: type[T]
) -> T:
    answer = demo_answers()[task]
    assert set(answer) == {"artifact", "choices", "question"}
    assert answer["question"] is None
    return model.model_validate(answer["artifact"])


def test_every_task_has_a_valid_answer() -> None:
    artifact("define.brief", IntakeBrief)
    reviews = {task: a for task, a in demo_answers().items() if task.startswith("review.")}
    assert set(reviews) == {"review.define", "review.design", "review.build"}
    for review in reviews.values():
        assert AiReview.model_validate({"reviewer": "r", **review}).score == 0.93


def test_stories_are_covered_by_components_and_tasks() -> None:
    stories = {s.id for s in artifact("define.requirements", RequirementsPrd).stories}
    design = artifact("design.architecture", DesignArchitecture)
    plan = artifact("design.plan", PlanTasks)
    components = {c.id for c in design.components}

    assert {c.story for c in design.story_coverage} == stories
    assert all(set(c.components) <= components for c in design.story_coverage)
    assert {story for task in plan.tasks for story in task.stories} == stories

    graph = {task.id: task.depends_on for task in plan.tasks}
    assert set(TopologicalSorter(graph).static_order()) == set(graph)


def test_code_matches_the_plan_and_every_criterion_has_a_test() -> None:
    code = artifact("build.code", CodeChange)
    plan = artifact("design.plan", PlanTasks)
    touches = [glob for task in plan.tasks for glob in task.touches]
    assert set(code.tasks) == {task.id for task in plan.tasks}
    assert all(any(fnmatch(f.path, glob) for glob in touches) for f in code.files)
    assert code.branch is None
    assert code.head_commit is None

    source = "\n".join(f.content for f in code.files)
    for story in artifact("define.requirements", RequirementsPrd).stories:
        assert story.id in code.stories
        for criterion in story.acceptance_criteria:
            assert f"def test_{re.sub(r'[^A-Za-z0-9]', '_', criterion.id)}_" in source


def test_build_records_one_internal_choice() -> None:
    raw = demo_answers()["build.code"]["choices"]
    [choice] = TypeAdapter(list[Choice]).validate_python(raw)
    assert choice.area is ChoiceArea.INTERNAL
    assert choice.chosen
    assert choice.alternatives


def test_demo_code_goes_from_commit_to_main(tmp_path: Path) -> None:
    workspace: Workspace = LocalGitWorkspace(tmp_path / "repo", NoSandbox())
    change = workspace.commit("w-1", artifact("build.code", CodeChange))
    results = workspace.run_checks(change)
    assert [(r.name, r.passed) for r in results] == [
        ("code", True),
        ("tests", True),
        ("security", True),
    ], results
    workspace.merge(change)
    assert (tmp_path / "repo" / "word_count" / "counter.py").is_file()
