"""Layer 1 checks: plain rules about the artifacts. Anything missing is a failure."""

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from fnmatch import fnmatchcase
from graphlib import CycleError, TopologicalSorter

from sf_core.artifacts import (
    ArtifactContent,
    CodeChange,
    DesignArchitecture,
    IntakeBrief,
    OpenQuestion,
    PlanTasks,
    RequirementsPrd,
)
from sf_core.gates import CheckResult, Decision, Finding
from sf_core.work import StageInput, StageOutput
from sf_core_sdk.interfaces import Workspace


def find[A](artifacts: Sequence[ArtifactContent], kind: type[A]) -> A | None:
    """The newest artifact of this type."""
    return next((a for a in reversed(artifacts) if isinstance(a, kind)), None)


def check_define(given: StageInput, output: StageOutput) -> list[CheckResult]:
    brief = find(output.artifacts, IntakeBrief)
    prd = find(output.artifacts, RequirementsPrd)
    if brief is None or prd is None:
        return [_missing("define", {"intake.brief": brief, "requirements.prd": prd})]
    criteria = [c.id for s in prd.stories for c in s.acceptance_criteria]
    return [
        _result(
            "define.questions-answered",
            [f for q in brief.open_questions for f in _question_findings(q, given.decisions)],
        ),
        _result(
            "define.stories-have-criteria",
            (
                _finding(f"define:story-without-criteria:{s.id}", f"{s.id} has no criteria")
                for s in prd.stories
                if not s.acceptance_criteria
            ),
        ),
        _result(
            "define.unique-ids",
            [
                *_duplicates("define:duplicate-story", (s.id for s in prd.stories)),
                *_duplicates("define:duplicate-criterion", criteria),
            ],
        ),
        _result(
            "define.goals-have-measures",
            (
                _finding(
                    f"define:goal-without-measure:{g.category}", f"No measure: {g.requirement}"
                )
                for g in prd.non_functional
                if not g.measure.strip()
            ),
        ),
    ]


def check_design(given: StageInput, output: StageOutput) -> list[CheckResult]:
    prd = find(given.upstream, RequirementsPrd)
    design = find(output.artifacts, DesignArchitecture)
    plan = find(output.artifacts, PlanTasks)
    if prd is None or design is None or plan is None:
        needed = {"requirements.prd": prd, "design.architecture": design, "plan.tasks": plan}
        return [_missing("design", needed)]

    stories = {s.id for s in prd.stories}
    must = [s.id for s in prd.stories if s.priority == "must"]
    components = {c.id for c in design.components}
    covered = {c.story for c in design.story_coverage}
    task_ids = {t.id for t in plan.tasks}
    planned = {story for t in plan.tasks for story in t.stories}
    return [
        _result(
            "design.must-stories-covered",
            (
                _finding(f"design:story-not-covered:{s}", f"No component delivers {s}")
                for s in must
                if s not in covered
            ),
        ),
        _result(
            "design.coverage-references",
            [
                *_unknown("design:unknown-story", covered, stories),
                *_unknown(
                    "design:unknown-component",
                    (c for entry in design.story_coverage for c in entry.components),
                    components,
                ),
            ],
        ),
        _result(
            "design.unique-ids",
            [
                *_duplicates("design:duplicate-component", (c.id for c in design.components)),
                *_duplicates("design:duplicate-task", (t.id for t in plan.tasks)),
            ],
        ),
        _result(
            "design.must-stories-planned",
            (
                _finding(f"design:story-without-task:{s}", f"No task delivers {s}")
                for s in must
                if s not in planned
            ),
        ),
        _result(
            "design.task-references",
            [
                finding
                for t in plan.tasks
                for finding in (
                    *_unknown(f"design:unknown-task-story:{t.id}", t.stories, stories),
                    *_unknown(f"design:unknown-dependency:{t.id}", t.depends_on, task_ids),
                )
            ],
        ),
        _result("design.no-task-cycles", _cycles(plan)),
    ]


def check_build(given: StageInput, output: StageOutput, workspace: Workspace) -> list[CheckResult]:
    prd = find(given.upstream, RequirementsPrd)
    plan = find(given.upstream, PlanTasks)
    change = find(output.artifacts, CodeChange)
    if prd is None or plan is None or change is None:
        needed = {"requirements.prd": prd, "plan.tasks": plan, "code.change": change}
        return [_missing("build", needed)]
    if not change.head_commit:
        finding = _finding("build:not-committed", "The change has no commit to check")
        return [_result("build.committed", [finding])]

    globs = [glob for t in plan.tasks for glob in t.touches]
    workspace_results = _workspace_checks(workspace, change)
    tested = _passed_tests(workspace_results)
    # The agent lists what it did, so what it left out must fail, not go unnoticed.
    planned = {story for t in plan.tasks for story in t.stories}
    return [
        _result(
            "build.whole-plan",
            [
                *_left_out("build:task-left-out", {t.id for t in plan.tasks}, change.tasks),
                *_left_out("build:story-left-out", planned, change.stories),
            ],
        ),
        _result(
            "build.references",
            [
                *_unknown("build:unknown-task", change.tasks, {t.id for t in plan.tasks}),
                *_unknown("build:unknown-story", change.stories, {s.id for s in prd.stories}),
            ],
        ),
        _result(
            "build.within-plan",
            (
                _finding(f"build:outside-plan:{f.path}", "The plan doesn't touch this file", f.path)
                for f in change.files
                if not any(_matches(f.path, glob) for glob in globs)
            ),
        ),
        _result(
            "build.unique-paths",
            _duplicates("build:duplicate-path", (f.path for f in change.files)),
        ),
        _result(
            "build.criteria-have-tests",
            (
                _finding(
                    f"build:criterion-without-test:{c.id}", f"No passed test is named after {c.id}"
                )
                for s in prd.stories
                if s.id in change.stories
                for c in s.acceptance_criteria
                if not _is_tested(c.id, tested)
            ),
        ),
        *workspace_results,
    ]


def _question_findings(asked: OpenQuestion, decisions: Iterable[Decision]) -> list[Finding]:
    """Only a person's recorded decision answers a question. The agent can't answer for them."""
    question = asked.question
    if not (asked.answer or "").strip():
        return [_finding(f"define:open-question:{question}", f"Not answered: {question}")]
    if any(
        d.by_person
        and (d.question, d.chosen) == (question, asked.answer)
        and asked.answered_by in (None, d.decided_by)
        for d in decisions
    ):
        return []
    return [_finding(f"define:made-up-answer:{question}", f"No person answered this: {question}")]


def _workspace_checks(workspace: Workspace, change: CodeChange) -> Sequence[CheckResult]:
    results = workspace.run_checks(change)
    if results:
        return results
    finding = _finding("build:not-checked", "The workspace ran no checks on this commit")
    return [_result("build.workspace-checks", [finding])]


def _finding(key: str, message: str, location: str | None = None) -> Finding:
    return Finding(key=key, message=message, location=location)


def _result(name: str, findings: Iterable[Finding]) -> CheckResult:
    found = list(findings)
    return CheckResult(name=name, passed=not found, findings=found)


def _missing(stage: str, needed: Mapping[str, ArtifactContent | None]) -> CheckResult:
    return _result(
        f"{stage}.artifacts-present",
        (
            _finding(f"{stage}:missing-artifact:{name}", f"There is no {name}")
            for name, artifact in needed.items()
            if artifact is None
        ),
    )


def _duplicates(key: str, ids: Iterable[str]) -> list[Finding]:
    return [
        _finding(f"{key}:{id_}", f"{id_} is used {count} times")
        for id_, count in Counter(ids).items()
        if count > 1
    ]


def _unknown(key: str, used: Iterable[str], known: set[str]) -> list[Finding]:
    return [_finding(f"{key}:{id_}", f"{id_} doesn't exist") for id_ in sorted(set(used) - known)]


def _left_out(key: str, expected: set[str], listed: Iterable[str]) -> list[Finding]:
    missing = sorted(expected - set(listed))
    return [_finding(f"{key}:{id_}", f"The change doesn't include {id_}") for id_ in missing]


def _cycles(plan: PlanTasks) -> list[Finding]:
    sorter = TopologicalSorter[str]()
    for task in plan.tasks:
        sorter.add(task.id, *task.depends_on)
    try:
        sorter.prepare()
    except CycleError as error:
        # Sorted, so the key doesn't depend on where the search entered the cycle.
        cycle = ",".join(sorted(set(error.args[1])))
        return [_finding(f"design:task-cycle:{cycle}", f"These tasks wait for each other: {cycle}")]
    return []


def _matches(path: str, glob: str) -> bool:
    """`**` spans any number of folders, everything else stays inside one.

    Paths like "src/../secrets" never match, because they don't say where they really point.
    """
    parts = path.split("/")
    if "\\" in path or not {"", ".", ".."}.isdisjoint(parts):
        return False
    reached = {0}  # how many parts of the path the glob may have used so far
    for segment in glob.split("/"):
        if segment == "**":
            reached = set(range(min(reached), len(parts) + 1))
        else:
            reached = {i + 1 for i in reached if i < len(parts) and fnmatchcase(parts[i], segment)}
        if not reached:
            return False
    return len(parts) in reached


def _passed_tests(results: Iterable[CheckResult]) -> list[str]:
    """Names of tests that really ran, from entries like "tests/test_x.py::test_name[case]".

    The file name and the case don't count, so only the test's own name can claim a criterion.
    """
    entries = [e.split("[")[0] for r in results if r.name == "tests" for e in r.evidence]
    return [e.rsplit("::", 1)[1] for e in entries if "::" in e]


def _is_tested(criterion_id: str, names: list[str]) -> bool:
    """S-1.AC-1 is tested by test_S_1_AC_1_adds_item, but not by test_S_1_AC_10."""
    wanted = re.sub(r"[^A-Za-z0-9]", "_", criterion_id)
    pattern = rf"(?<![A-Za-z0-9]){wanted}(?![A-Za-z0-9])"
    return any(re.search(pattern, name) for name in names)
