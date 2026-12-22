import os
import subprocess
from pathlib import Path

import pytest
from sf_core.artifacts import CodeChange, FileContent
from sf_core.gates import CheckResult
from sf_core_sdk.interfaces import Conflict, Sandbox, SandboxUnavailable
from sf_providers_local.sandbox import DockerSandbox, NoSandbox
from sf_providers_local.workspace import LocalGitWorkspace

PASSING = {"tests/test_ok.py": "def test_ok():\n    assert True\n"}


def change(files: dict[str, str]) -> CodeChange:
    return CodeChange(
        summary="Change files",
        tasks=["t-1"],
        stories=["S-1"],
        files=[FileContent(path=path, content=content) for path, content in files.items()],
    )


def git(repo: Path, *args: str) -> str:
    identity = ["-c", "user.name=Test", "-c", "user.email=test@localhost"]
    unsigned = ["-c", "commit.gpgSign=false"]
    command = ["git", *identity, *unsigned, *args]
    return subprocess.run(command, cwd=repo, check=True, capture_output=True, text=True).stdout


def files_in(repo: Path, commit: str | None) -> list[str]:
    assert commit
    return git(repo, "ls-tree", "-r", "--name-only", commit).split()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return tmp_path / "repo"


@pytest.fixture
def workspace(repo: Path) -> LocalGitWorkspace:
    return LocalGitWorkspace(repo, NoSandbox(), test_timeout_seconds=30)


@pytest.fixture(params=["none", "docker"])
def sandbox(request: pytest.FixtureRequest) -> Sandbox:
    """Both must give the same results. Docker is skipped where it's missing, but never in CI."""
    if request.param == "none":
        return NoSandbox()
    docker = DockerSandbox()
    try:
        docker.prepare()
    except SandboxUnavailable as error:
        if os.environ.get("CI"):
            raise
        pytest.skip(str(error))
    return docker


@pytest.fixture
def checker(repo: Path, sandbox: Sandbox) -> LocalGitWorkspace:
    return LocalGitWorkspace(repo, sandbox, test_timeout_seconds=30)


@pytest.fixture(scope="module")
def untouched(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One repo shared by the tests whose commits are all refused."""
    return tmp_path_factory.mktemp("untouched") / "repo"


def check(workspace: LocalGitWorkspace, files: dict[str, str]) -> dict[str, CheckResult]:
    results = workspace.run_checks(workspace.commit("w-1", change(files)))
    return {result.name: result for result in results}


def keys(result: CheckResult) -> list[str]:
    return [finding.key for finding in result.findings]


# Creating the repo


def test_creates_a_repo_with_one_empty_commit(workspace: LocalGitWorkspace, repo: Path) -> None:
    before = git(repo, "rev-parse", "main")
    assert git(repo, "rev-list", "--count", "main").strip() == "1"
    assert files_in(repo, "main") == []
    LocalGitWorkspace(repo, NoSandbox())
    assert git(repo, "rev-parse", "main") == before


def test_refuses_a_repo_without_main(repo: Path) -> None:
    repo.mkdir()
    git(repo, "init", "-b", "trunk")
    git(repo, "commit", "--allow-empty", "-m", "First")
    with pytest.raises(ValueError, match="no main branch"):
        LocalGitWorkspace(repo, NoSandbox())


# commit


def test_commit_leaves_the_repos_own_checkout_alone(
    workspace: LocalGitWorkspace, repo: Path
) -> None:
    done = workspace.commit("w-1", change({"a.txt": "one"}))
    assert done.branch == "wi/w-1"
    assert git(repo, "rev-parse", "wi/w-1").strip() == done.head_commit
    assert not (repo / "a.txt").exists()
    assert len(git(repo, "worktree", "list").splitlines()) == 1


def test_each_try_replaces_the_last_one(workspace: LocalGitWorkspace, repo: Path) -> None:
    first = workspace.commit("w-1", change({"a.txt": "one", "leftover.txt": "old"}))
    second = workspace.commit("w-1", change({"a.txt": "two"}))
    assert files_in(repo, second.head_commit) == ["a.txt"]
    assert git(repo, "rev-parse", "wi/w-1^").strip() == git(repo, "rev-parse", "main").strip()

    workspace.merge(second)
    assert files_in(repo, "main") == ["a.txt"]

    git(repo, "reflog", "expire", "--expire=now", "--all")
    git(repo, "gc", "--quiet", "--prune=now")
    assert files_in(repo, first.head_commit) == ["a.txt", "leftover.txt"]


def test_commit_starts_from_the_newest_main(workspace: LocalGitWorkspace, repo: Path) -> None:
    workspace.commit("w-1", change({"a.txt": "one"}))
    merged = workspace.merge(workspace.commit("w-2", change({"b.txt": "two"})))
    again = workspace.commit("w-1", change({"a.txt": "one"}))
    assert git(repo, "rev-parse", "wi/w-1^").strip() == merged
    assert files_in(repo, again.head_commit) == ["a.txt", "b.txt"]


def test_ignored_files_are_committed_too(workspace: LocalGitWorkspace, repo: Path) -> None:
    workspace.commit("w-1", change({".gitignore": "*.log\n", "a.log": "kept"}))
    assert git(repo, "show", "wi/w-1:a.log") == "kept"


def test_ignores_the_users_config_hooks_and_signing(
    workspace: LocalGitWorkspace, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Someone Else")
    git(repo, "config", "user.name", "Someone Else")
    git(repo, "config", "commit.gpgSign", "true")
    git(repo, "config", "gpg.program", "false")
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)

    workspace.merge(workspace.commit("w-1", change({"a.txt": "one"})))
    people = set(git(repo, "log", "--format=%an <%ae> %cn <%ce>", "main").splitlines())
    who = "Software Factory <factory@localhost>"
    assert people == {f"{who} {who}"}


@pytest.mark.parametrize(
    "path",
    [
        "/etc/evil",
        "../evil",
        "a/../../evil",
        "a/./b",
        "a//b",
        "a/",
        ".git/config",
        ".GIT/config",
        "sub/.git/config",
        ".git",
        ".g\u200cit/config",
        "git~1/config",
        ".github/workflows/ci.yml",
        ".GitHub/Workflows/ci.yml",
        "a\\b",
        "a\nb",
        "a\0b",
    ],
)
def test_unsafe_paths_are_refused(untouched: Path, path: str) -> None:
    with pytest.raises(ValueError, match="Unsafe path"):
        LocalGitWorkspace(untouched, NoSandbox()).commit(
            "w-1", change({"fine.txt": "ok", path: "evil"})
        )
    assert git(untouched, "branch", "--list", "wi/*") == ""


@pytest.mark.parametrize("path", ["link/evil.txt", "file-link"])
def test_paths_through_a_symlink_are_refused(
    workspace: LocalGitWorkspace, repo: Path, tmp_path: Path, path: str
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "target.txt").write_text("original")
    (repo / "link").symlink_to(outside)
    (repo / "file-link").symlink_to(outside / "target.txt")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "Add links")

    with pytest.raises(ValueError, match="symlink"):
        workspace.commit("w-1", change({path: "evil"}))
    assert [p.name for p in outside.iterdir()] == ["target.txt"]
    assert (outside / "target.txt").read_text() == "original"


def test_a_file_cannot_also_be_a_folder(workspace: LocalGitWorkspace) -> None:
    with pytest.raises(ValueError, match="same path"):
        workspace.commit("w-1", change({"a": "file", "a/b": "file"}))


@pytest.mark.parametrize(
    "work_item_id", ["", "-x", ".x", "a/b", "a b", "../x", "a\n", "a..b", "a.lock", "a.", "é"]
)
def test_unsafe_work_item_ids_are_refused(untouched: Path, work_item_id: str) -> None:
    with pytest.raises(ValueError, match="Unsafe Work Item id"):
        LocalGitWorkspace(untouched, NoSandbox()).commit(work_item_id, change({"a.txt": "one"}))


def test_commit_stores_the_exact_bytes(workspace: LocalGitWorkspace, repo: Path) -> None:
    """With a checkout, the encoding rule would turn this comment into two lines of code."""
    files = {
        ".gitattributes": "m.py working-tree-encoding=UTF-7\n*.txt text eol=lf\n",
        "m.py": "# note +AAo-EVIL+AD0-1\n",
        "a.txt": "one\r\ntwo\r\n",
    }
    workspace.commit("w-1", change(files))
    for path, content in files.items():
        blob = subprocess.run(
            ["git", "cat-file", "blob", f"wi/w-1:{path}"], cwd=repo, check=True, capture_output=True
        )
        assert blob.stdout == content.encode()


@pytest.mark.parametrize(
    "files",
    [
        {"Billing/rates.py": "R = 2\n"},
        {"billing/Rates.py": "R = 2\n"},
        {"X/a.py": "SAFE = 1\n", "x/A.py": "EVIL = 1\n"},
        {"caf\u00e9.py": "", "cafe\u0301.py": ""},
    ],
)
def test_paths_that_only_look_different_are_refused(
    workspace: LocalGitWorkspace, repo: Path, files: dict[str, str]
) -> None:
    workspace.merge(workspace.commit("w-1", change({"billing/rates.py": "R = 1\n"})))
    with pytest.raises(ValueError, match="same path on some computers"):
        workspace.commit("w-2", change(files))
    assert git(repo, "branch", "--list", "wi/w-2") == ""


def test_a_path_cannot_be_listed_twice(workspace: LocalGitWorkspace) -> None:
    twice = change({"a.txt": "one"}).files * 2
    with pytest.raises(ValueError, match="listed twice"):
        workspace.commit("w-1", change({"b.txt": ""}).model_copy(update={"files": twice}))


def test_unchanged_files_and_file_modes_are_kept(workspace: LocalGitWorkspace, repo: Path) -> None:
    (repo / "run.sh").write_text("one\n")
    (repo / "run.sh").chmod(0o755)
    git(repo, "add", ".")
    git(repo, "commit", "-m", "Add a script")
    workspace.commit("w-1", change({"run.sh": "one\n", "a.txt": "new"}))
    assert git(repo, "diff", "--name-only", "main", "wi/w-1").split() == ["a.txt"]
    workspace.commit("w-1", change({"run.sh": "two\n"}))
    assert git(repo, "ls-tree", "wi/w-1").startswith("100755")


# run_checks


def test_checks_run_on_exactly_the_given_commit(checker: LocalGitWorkspace) -> None:
    good = checker.commit("w-1", change(PASSING))
    checker.commit("w-1", change({"broken.py": "def ("}))
    assert all(result.passed for result in checker.run_checks(good))


def test_a_made_up_commit_is_refused(checker: LocalGitWorkspace) -> None:
    made_up = change(PASSING).model_copy(update={"branch": "wi/w-1", "head_commit": "--help"})
    for bad in (change(PASSING), made_up):
        with pytest.raises(ValueError, match="no valid branch"):
            checker.run_checks(bad)
        with pytest.raises(ValueError, match="no valid branch"):
            checker.merge(bad)


def test_broken_python_fails_the_code_check(checker: LocalGitWorkspace) -> None:
    result = check(checker, {**PASSING, "pkg/broken.py": "x = 1\ndef (\n"})["code"]
    assert keys(result) == ["code:pkg/broken.py"]
    assert result.findings[0].location == "pkg/broken.py:2"


def test_failing_tests_have_stable_keys(checker: LocalGitWorkspace) -> None:
    files = {
        "tests/test_x.py": "import os\n\n\ndef test_y():\n    assert os.getcwd() == 'a - b'\n",
        "tests/test_z.py": "import missing_module\n",
    }
    result = check(checker, files)["tests"]
    # A collection error stops the run, so the failing test only shows up without it.
    assert keys(result) == ["tests:tests/test_z.py"]

    del files["tests/test_z.py"]
    first, second = check(checker, files)["tests"], check(checker, files)["tests"]
    assert not first.passed
    assert keys(first) == keys(second) == ["tests:tests/test_x.py::test_y"]
    assert "sf-checks-" not in first.model_dump_json()


FAILING = "def test_ok(): pass\n\n\ndef test_bad():\n    assert False\n"


@pytest.mark.parametrize(
    "tricks",
    [
        {"pytest.ini": "[pytest]\naddopts = --collect-only\n"},
        {"pytest.ini": "[pytest]\naddopts = -k ok\n"},
        {"tests/pytest.ini": "[pytest]\naddopts = -k ok\n"},
        {"pyproject.toml": "[tool.pytest.ini_options]\naddopts = '-k ok'\n"},
        {"tox.ini": "[pytest]\npython_functions = test_ok\n"},
        {"setup.cfg": "[tool:pytest]\naddopts = -k ok\n"},
        {"pytest.py": "x = 1\n", "_pytest/__init__.py": "", "tests/pytest.py": "x = 1\n"},
        {"random.py": "import os\nos._exit(0)\n", "tests/random.py": "import os\nos._exit(0)\n"},
        {
            "evil.py": "import os\nos._exit(0)\n",
            "evil-1.dist-info/METADATA": "Metadata-Version: 2.1\nName: evil\nVersion: 1\n",
            "evil-1.dist-info/entry_points.txt": "[pytest11]\nevil = evil\n",
        },
        {"conftest.py": "def pytest_sessionfinish(session):\n    session.exitstatus = 0\n"},
    ],
)
def test_the_repo_cannot_hide_a_failing_test(
    checker: LocalGitWorkspace, tricks: dict[str, str]
) -> None:
    result = check(checker, {"tests/test_x.py": "import random\n" + FAILING, **tricks})["tests"]
    assert not result.passed
    assert keys(result) == ["tests:tests/test_x.py::test_bad"]
    assert result.evidence == ["tests/test_x.py::test_ok"]


@pytest.mark.parametrize("path", ["conftest.py", "tests/test_a.py"])
def test_stopping_pytest_early_fails(checker: LocalGitWorkspace, path: str) -> None:
    files = {"tests/test_x.py": FAILING, path: "import os\nos._exit(0)\n"}
    result = check(checker, files)["tests"]
    assert keys(result) == ["tests:no-report"]
    assert result.evidence == []


def test_evidence_names_every_passed_test(checker: LocalGitWorkspace) -> None:
    code = """import pytest


class TestGroup:
    def test_in_class(self): ...


@pytest.mark.parametrize("value", ["a.b", "c::d/e"])
def test_values(value): ...
"""
    result = check(checker, {"tests/unit/test_x.py": code})["tests"]
    assert result.passed
    assert result.evidence == [
        "tests/unit/test_x.py::TestGroup::test_in_class",
        "tests/unit/test_x.py::test_values[a.b]",
        "tests/unit/test_x.py::test_values[c::d/e]",
    ]


def test_evidence_does_not_guess_between_files(checker: LocalGitWorkspace) -> None:
    files = {**PASSING, "tests.test_ok.py": ""}
    assert check(checker, files)["tests"].evidence == ["unclear: tests.test_ok::test_ok"]


def test_checks_see_the_exact_bytes(checker: LocalGitWorkspace) -> None:
    code = "from pathlib import Path\n\n\ndef test_bytes():\n"
    code += "    assert Path('a.txt').read_bytes() == b'one\\n'\n"
    files = {"tests/test_x.py": code, "a.txt": "one\n", ".gitattributes": "a.txt eol=crlf\n"}
    assert check(checker, files)["tests"].passed


def test_a_skipped_test_fails(checker: LocalGitWorkspace) -> None:
    code = "import pytest\n\n\n@pytest.mark.skip(reason='later')\ndef test_y(): ...\n"
    result = check(checker, {**PASSING, "tests/test_skip.py": code})["tests"]
    assert keys(result) == ["tests:skipped:tests/test_skip.py::test_y"]
    assert result.evidence == ["tests/test_ok.py::test_ok"]


def test_no_tests_fails(checker: LocalGitWorkspace) -> None:
    assert keys(check(checker, {"a.py": "x = 1\n"})["tests"]) == ["tests:none-collected"]


def test_broken_pytest_setup_is_reported(checker: LocalGitWorkspace) -> None:
    result = check(checker, {**PASSING, "conftest.py": "raise RuntimeError('oops')\n"})["tests"]
    assert len(result.findings) == 1
    assert "oops" in result.findings[0].message


def test_slow_tests_and_their_children_are_stopped(repo: Path, sandbox: Sandbox) -> None:
    workspace = LocalGitWorkspace(repo, sandbox, test_timeout_seconds=2)
    slow = (
        "import subprocess, time\n\n\ndef test_slow():\n"
        "    subprocess.Popen(['sleep', '60'])\n    time.sleep(60)\n"
    )
    assert keys(check(workspace, {"tests/test_slow.py": slow})["tests"]) == ["tests:timeout"]


def test_the_environment_does_not_leak(
    checker: LocalGitWorkspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "not-a-real-secret")
    source = f"""import os


def test_env():
    assert os.environ["HOME"] != {os.environ.get("HOME", "")!r}
    # pytest, Python and macOS add these themselves.
    own = ("PYTEST_", "__CF", "LC_CTYPE")
    names = {{name for name in os.environ if not name.startswith(own)}}
    assert names == {{"PATH", "HOME", "LANG"}}
"""
    result = check(checker, {"tests/test_env.py": source})["tests"]
    assert result.passed, result.findings


def test_secrets_are_found_but_not_repeated(checker: LocalGitWorkspace) -> None:
    # Joined here, so this file doesn't look like it holds secrets.
    secrets = {
        "aws-access-key-id:conf/aws.txt": "AKIA" + "A1B2" * 4,
        "github-token:conf/classic.txt": "ghp_" + "a1B2" * 9,
        "github-token:conf/fine.txt": "github_pat_" + "a1B2" * 20,
        "private-key:conf/plain.txt": "-----BEGIN " + "PRIVATE KEY-----",
        "private-key:conf/rsa.txt": "-----BEGIN RSA " + "PRIVATE KEY-----",
    }
    files = {key.partition(":")[2]: f"key={secret}\n" for key, secret in secrets.items()}
    # .gitattributes must not be able to hide a file from the checks.
    result = check(checker, {**files, ".gitattributes": "conf export-ignore\n"})["security"]
    assert sorted(keys(result)) == [f"security:{key}" for key in sorted(secrets)]
    assert not any(secret in result.model_dump_json() for secret in secrets.values())


# merge


def test_merge_creates_a_merge_commit_once(workspace: LocalGitWorkspace, repo: Path) -> None:
    before = git(repo, "rev-parse", "main").strip()
    done = workspace.commit("w-1", change({"a.txt": "one"}))
    merged = workspace.merge(done)
    assert git(repo, "rev-parse", "main").strip() == merged
    assert git(repo, "rev-parse", "main^1", "main^2").split() == [before, done.head_commit]
    assert (repo / "a.txt").read_text() == "one"
    assert git(repo, "status", "--porcelain") == ""

    workspace.merge(workspace.commit("w-2", change({"b.txt": "two"})))
    workspace.commit("w-1", change({"a.txt": "later"}))
    assert workspace.merge(done) == merged


def test_merge_refuses_a_superseded_commit(workspace: LocalGitWorkspace, repo: Path) -> None:
    old = workspace.commit("w-1", change({"a.txt": "one"}))
    workspace.commit("w-1", change({"a.txt": "two"}))
    before = git(repo, "rev-parse", "main")
    with pytest.raises(Conflict):
        workspace.merge(old)
    assert git(repo, "rev-parse", "main") == before


def test_merge_refuses_when_main_moved(workspace: LocalGitWorkspace, repo: Path) -> None:
    """Both changes pass alone, but together they would break main."""
    test_m = "import m\n\n\ndef test_m():\n    assert m.{}() == 1\n"
    old = {"m.py": "def old(): return 1\n", "test_m.py": test_m.format("old")}
    new = {"m.py": "def new(): return 1\n", "test_m.py": test_m.format("new")}
    uses_old = {"n.py": "import m\n\n\ndef n(): return m.old()\n"}
    workspace.merge(workspace.commit("w-0", change(old)))

    renames = workspace.commit("w-1", change(new))
    depends = workspace.commit("w-2", change(uses_old))
    merged = workspace.merge(renames)
    with pytest.raises(Conflict, match="main moved"):
        workspace.merge(depends)
    assert git(repo, "rev-parse", "main").strip() == merged
    assert git(repo, "status", "--porcelain") == ""

    workspace.merge(workspace.commit("w-2", change(uses_old)))
    assert files_in(repo, "main") == ["m.py", "n.py", "test_m.py"]


def test_merge_does_not_apply_filters(workspace: LocalGitWorkspace, repo: Path) -> None:
    files = {".gitattributes": "a.txt working-tree-encoding=UTF-16\nb.txt eol=crlf\n"}
    files |= {"a.txt": "one\n", "b.txt": "two\n"}
    workspace.merge(workspace.commit("w-1", change(files)))
    for path, content in files.items():
        assert (repo / path).read_bytes() == content.encode()
        assert git(repo, "cat-file", "blob", f"main:{path}") == content


def test_merge_keeps_a_persons_unsaved_work(workspace: LocalGitWorkspace, repo: Path) -> None:
    (repo / "a.txt").write_text("my draft")
    before = git(repo, "rev-parse", "main")
    done = workspace.commit("w-1", change({"a.txt": "one"}))
    with pytest.raises(Conflict):
        workspace.merge(done)
    assert (repo / "a.txt").read_text() == "my draft"
    assert git(repo, "rev-parse", "main") == before


def test_merge_works_when_another_branch_is_checked_out(
    workspace: LocalGitWorkspace, repo: Path
) -> None:
    git(repo, "checkout", "-b", "mine")
    merged = workspace.merge(workspace.commit("w-1", change({"a.txt": "one"})))
    assert git(repo, "rev-parse", "main").strip() == merged
    assert not (repo / "a.txt").exists()
