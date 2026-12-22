"""A Git repo on this machine, and a place to run its checks.

WARNING: the tested code runs WITHOUT a sandbox. It has your user's access to files and the
network. Only use this with the fake model until Docker sandboxes exist.

The test result can't be faked with files or settings in the repo, but code that runs inside the
tests could still forge the report. That is why `sf_agents` sends every change to `conftest.py`
or to test settings to a person.
"""

import os
import re
import signal
import subprocess
import sys
import tempfile
import unicodedata
import warnings
from collections.abc import Iterable, Mapping
from contextlib import suppress
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree

from sf_core.artifacts import CodeChange
from sf_core.gates import CheckResult, Finding
from sf_core_sdk.interfaces import Conflict

GIT_TIMEOUT_SECONDS = 60
MAIN = "refs/heads/main"
EXECUTABLE, SYMLINK, SUBMODULE = "100755", "120000", "160000"

# The repo comes last on the path, so its files can't replace pytest or the standard library.
_PYTEST = "import sys, pytest; sys.path.append(sys.argv[1]); sys.exit(pytest.main(sys.argv[2:]))"

_WORK_ITEM_ID = re.compile(r"(?![-.])[A-Za-z0-9._-]+")
_COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_SECRETS = {
    "aws-access-key-id": re.compile(rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    "private-key": re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----"),
    "github-token": re.compile(rb"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})"),
}
_GIT_OPTIONS = (
    f"core.hooksPath={os.devnull}",
    "core.fsmonitor=false",
    "core.autocrlf=false",
    "gc.auto=0",
)


class _Entry(NamedTuple):
    mode: str
    blob: str


type _Tree = dict[str, _Entry]


class LocalGitWorkspace:
    """Implements Workspace.

    Commits are built straight from the bytes in `CodeChange`, without a checkout. So filters,
    line ending rules and the file system can't change what was approved.
    """

    def __init__(self, repo: Path, test_timeout_seconds: float = 300) -> None:
        self._repo = repo.resolve()
        self._test_timeout = test_timeout_seconds
        self._repo.mkdir(parents=True, exist_ok=True)
        if not (self._repo / ".git").exists():
            self._git("init", "--quiet", "--initial-branch=main")
        if self._resolve(MAIN) is None:
            if self._resolve("HEAD") is not None:
                raise ValueError(f"{self._repo} has commits but no main branch")
            empty_tree = self._git("mktree")
            first = self._git("commit-tree", empty_tree, "-m", "Initial commit")
            self._git("update-ref", MAIN, first)

    def commit(self, work_item_id: str, change: CodeChange) -> CodeChange:
        """Always one commit on top of main, so `change.files` is everything that would merge."""
        branch = _branch_name(work_item_id)
        files = _file_bytes(change)
        main = self._git("rev-parse", MAIN)
        before = self._tree(main)
        _check_fit(files, before)
        previous = self._resolve(f"refs/heads/{branch}")

        tree = self._write_tree(main, before, files)
        head = self._git("commit-tree", tree, "-p", main, "-m", change.summary)
        self._check_commit(head, before, files)
        # Keeps this try readable after a later one takes over the branch.
        self._git("update-ref", f"refs/factory/tries/{head}", head)
        # The last argument is what the branch must still point to. Zeros mean "doesn't exist".
        expected = previous or "0" * len(head)
        if self._run_git("update-ref", f"refs/heads/{branch}", head, expected).returncode:
            raise Conflict(f"{branch} moved while committing")
        return change.model_copy(update={"branch": branch, "head_commit": head})

    def run_checks(self, change: CodeChange) -> list[CheckResult]:
        """The tested code runs without a sandbox (see the module docstring)."""
        _, head = _committed(change)
        with tempfile.TemporaryDirectory(prefix="sf-checks-") as name:
            temp = Path(name).resolve()
            code = temp / "code"
            code.mkdir()
            self._export(head, code)
            # Tests run last, because they could change the files.
            compiled, secrets = _check_code(code), _check_secrets(code)
            return [compiled, _check_tests(code, temp, self._test_timeout), secrets]

    def merge(self, change: CodeChange) -> str:
        branch, head = _committed(change)
        merged = self._existing_merge(head)
        if merged:
            return merged
        if self._resolve(f"refs/heads/{branch}") != head:
            raise Conflict(f"{branch} is no longer at {head}")
        main = self._git("rev-parse", MAIN)
        if self._git("rev-list", "--parents", "--max-count=1", head).split() != [head, main]:
            raise Conflict(f"main moved since {head} was made, so the result was never checked")
        # main has nothing new, so the merged files are exactly the checked ones.
        message = f"Merge {branch}: {change.summary}"
        merged = self._git("commit-tree", f"{head}^{{tree}}", "-p", main, "-p", head, "-m", message)
        self._move_main(main, merged)
        return merged

    def _existing_merge(self, head: str) -> str | None:
        merges = self._git("rev-list", "--first-parent", "--merges", "--parents", MAIN)
        for line in merges.splitlines():
            commit, _, *merged_parents = line.split()
            if head in merged_parents:
                return commit
        return None

    def _move_main(self, before: str, after: str) -> None:
        """Move main, and its files too if the repo has main checked out."""
        if self._run_git("symbolic-ref", "--quiet", "HEAD").stdout.decode().strip() == MAIN:
            # Reading attributes from an empty tree turns filters off for these files.
            no_filters = {"GIT_ATTR_SOURCE": self._git("mktree")}
            result = self._run_git("merge", "--quiet", "--ff-only", after, env=no_filters)
        else:
            result = self._run_git("update-ref", MAIN, after, before)
        if result.returncode:
            raise Conflict(f"main can't take the merge: {_error(result)}")

    def _write_tree(self, main: str, before: _Tree, files: Mapping[str, bytes]) -> str:
        with tempfile.TemporaryDirectory(prefix="sf-commit-") as name:
            temp = Path(name).resolve()
            contents = [temp / str(number) for number in range(len(files))]
            for path, content in zip(contents, files.values(), strict=True):
                path.write_bytes(content)
            blobs = self._git(
                "hash-object", "-w", "--no-filters", "--stdin-paths", stdin=_lines(contents)
            ).split()
            entries = b"".join(
                f"{before[path].mode if path in before else '100644'} {blob}\t{path}\0".encode()
                for path, blob in zip(files, blobs, strict=True)
            )
            index = {"GIT_INDEX_FILE": str(temp / "index")}
            self._git("read-tree", main, env=index)
            self._git("update-index", "-z", "--index-info", stdin=entries, env=index)
            return self._git("write-tree", env=index)

    def _check_commit(self, head: str, before: _Tree, files: Mapping[str, bytes]) -> None:
        """The commit must hold exactly the listed files and bytes, and change nothing else."""
        after = self._tree(head)
        changed = {path for path in before.keys() | after if before.get(path) != after.get(path)}
        blobs = self._blobs(after[path].blob for path in files if path in after)
        wrong = {
            path
            for path, content in files.items()
            if path not in after or blobs[after[path].blob] != content
        }
        wrong |= changed - files.keys()
        if wrong:
            raise ValueError(f"The commit differs from the listed files: {sorted(wrong)}")

    def _export(self, commit: str, folder: Path) -> None:
        """Write the exact bytes of a commit. `git checkout` and `git archive` apply filters."""
        tree = self._tree(commit)
        blobs = self._blobs(entry.blob for entry in tree.values() if entry.mode != SUBMODULE)
        for path, entry in tree.items():
            target = folder / path
            target.parent.mkdir(parents=True, exist_ok=True)
            if entry.mode == SUBMODULE:
                target.mkdir()
            elif entry.mode == SYMLINK:
                target.symlink_to(os.fsdecode(blobs[entry.blob]))
            else:
                # "x" fails if two paths are the same file on this file system.
                with target.open("xb") as file:
                    file.write(blobs[entry.blob])
                if entry.mode == EXECUTABLE:
                    target.chmod(0o755)

    def _tree(self, commit: str) -> _Tree:
        """Every file in a commit, by path."""
        result = self._run_git("ls-tree", "-r", "-z", "--full-tree", commit)
        _raise_on_error(result)
        tree: _Tree = {}
        for line in result.stdout.split(b"\0")[:-1]:
            details, _, path = line.partition(b"\t")
            mode, _, blob = details.decode().split()
            tree[os.fsdecode(path)] = _Entry(mode, blob)
        return tree

    def _blobs(self, ids: Iterable[str]) -> dict[str, bytes]:
        """The raw bytes of each blob."""
        wanted = list(dict.fromkeys(ids))
        result = self._run_git("cat-file", "--batch", stdin=_lines(wanted))
        _raise_on_error(result)
        # For each id: "<id> blob <size>", a new line, the bytes, and another new line.
        blobs: dict[str, bytes] = {}
        start = 0
        for blob in wanted:
            end = result.stdout.index(b"\n", start)
            size = int(result.stdout[start:end].split()[2])
            blobs[blob] = result.stdout[end + 1 : end + 1 + size]
            start = end + size + 2
        return blobs

    def _resolve(self, ref: str) -> str | None:
        result = self._run_git("rev-parse", "--verify", "--quiet", ref)
        return result.stdout.decode().strip() or None

    def _git(self, *args: str, stdin: bytes = b"", env: Mapping[str, str] | None = None) -> str:
        result = self._run_git(*args, stdin=stdin, env=env)
        _raise_on_error(result)
        return result.stdout.decode().strip()

    def _run_git(
        self, *args: str, stdin: bytes = b"", env: Mapping[str, str] | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        """Run git with a fixed identity, and without the user's config or hooks."""
        options = [part for option in _GIT_OPTIONS for part in ("-c", option)]
        return subprocess.run(  # noqa: S603 - argument list, no shell, inputs are validated
            ["git", *options, *args],  # noqa: S607 - git is found on PATH
            cwd=self._repo,
            env={
                "PATH": os.environ.get("PATH", os.defpath),
                "LANG": "C.UTF-8",
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_NO_REPLACE_OBJECTS": "1",
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_AUTHOR_NAME": "Software Factory",
                "GIT_AUTHOR_EMAIL": "factory@localhost",
                "GIT_COMMITTER_NAME": "Software Factory",
                "GIT_COMMITTER_EMAIL": "factory@localhost",
                **(env or {}),
            },
            input=stdin,
            capture_output=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )


def _lines(values: Iterable[object]) -> bytes:
    return "".join(f"{value}\n" for value in values).encode()


def _error(result: subprocess.CompletedProcess[bytes]) -> str:
    return result.stderr.decode("utf-8", "replace").strip()


def _raise_on_error(result: subprocess.CompletedProcess[bytes]) -> None:
    if result.returncode:
        raise RuntimeError(f"git failed ({result.returncode}): {_error(result)}")


def _branch_name(work_item_id: str) -> str:
    # Git itself refuses names with "..", or that end in "." or ".lock".
    if (
        not _WORK_ITEM_ID.fullmatch(work_item_id)
        or ".." in work_item_id
        or work_item_id.endswith((".", ".lock"))
    ):
        raise ValueError(f"Unsafe Work Item id: {work_item_id!r}")
    return f"wi/{work_item_id}"


def _committed(change: CodeChange) -> tuple[str, str]:
    """The branch and commit, checked because an agent could have made them up."""
    branch, head = change.branch or "", change.head_commit or ""
    if not branch.startswith("wi/") or not _COMMIT.fullmatch(head):
        raise ValueError("The change has no valid branch and commit yet")
    return _branch_name(branch.removeprefix("wi/")), head


def _check_path(path: str) -> None:
    parts = path.split("/")
    # Some file systems ignore case, invisible characters, and dots or spaces at the end.
    plain = [
        "".join(c for c in part if unicodedata.category(c) != "Cf").casefold().rstrip(". ")
        for part in parts
    ]
    if (
        any(part in ("", ".", "..") for part in parts)
        or "\\" in path
        or any(unicodedata.category(c) == "Cc" for c in path)
        or any(part == ".git" or part.startswith("git~") for part in plain)
        or plain[:2] == [".github", "workflows"]
    ):
        raise ValueError(f"Unsafe path: {path!r}")


def _file_bytes(change: CodeChange) -> dict[str, bytes]:
    """The bytes to store for each path."""
    files: dict[str, bytes] = {}
    for file in change.files:
        _check_path(file.path)
        if file.path in files:
            raise ValueError(f"The path is listed twice: {file.path!r}")
        try:
            file.path.encode()
            files[file.path] = file.content.encode()
        except UnicodeEncodeError as error:
            raise ValueError(f"Not valid Unicode text: {file.path!r}") from error
    return files


def _prefixes(path: str) -> list[str]:
    """The path and every folder above it: a/b/c gives a, a/b and a/b/c."""
    parts = path.split("/")
    return ["/".join(parts[: count + 1]) for count in range(len(parts))]


def _fold(path: str) -> str:
    """The same for all spellings that macOS or Windows treat as one file."""
    return unicodedata.normalize("NFD", unicodedata.normalize("NFD", path).casefold())


def _check_fit(files: Mapping[str, bytes], main: _Tree) -> None:
    """Refuse paths that mean something else, or nothing, next to the files in main."""
    known = {prefix for path in main for prefix in _prefixes(path)}
    spellings = {_fold(prefix): prefix for prefix in known}
    all_files = main.keys() | files
    folders = {prefix for path in all_files for prefix in _prefixes(path)[:-1]}
    for path in files:
        for prefix in _prefixes(path):
            if prefix in main and main[prefix].mode in (SYMLINK, SUBMODULE):
                raise ValueError(f"Unsafe path, it uses the symlink or submodule {prefix!r}")
            if prefix in all_files and prefix in folders:
                raise ValueError(f"A file and a folder have the same path: {prefix!r}")
            other = spellings.setdefault(_fold(prefix), prefix)
            if other != prefix and prefix not in known:
                raise ValueError(f"{prefix!r} and {other!r} are the same path on some computers")


def _files(root: Path) -> list[tuple[str, Path]]:
    """Real files only, with their path in the repo. Symlinks could point outside it."""
    return [
        (path.relative_to(root).as_posix(), path)
        for path in sorted(root.rglob("*"))
        if path.is_file() and not path.is_symlink()
    ]


def _result(name: str, findings: list[Finding]) -> CheckResult:
    return CheckResult(name=name, passed=not findings, findings=findings)


def _check_code(root: Path) -> CheckResult:
    findings: list[Finding] = []
    for name, path in _files(root):
        if path.suffix != ".py":
            continue
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                compile(path.read_bytes(), name, "exec", dont_inherit=True)
        except (SyntaxError, ValueError, OverflowError, RecursionError, MemoryError) as error:
            line = error.lineno if isinstance(error, SyntaxError) else None
            findings.append(
                Finding(
                    key=f"code:{name}",
                    message=f"Doesn't compile: {error}",
                    location=f"{name}:{line}" if line else name,
                )
            )
    return _result("code", findings)


def _check_secrets(root: Path) -> CheckResult:
    findings = [
        Finding(
            key=f"security:{kind}:{name}",
            message=f"Looks like a secret ({kind}). Remove it from the code.",
            location=name,
        )
        for name, path in _files(root)
        for kind, pattern in _SECRETS.items()
        if pattern.search(path.read_bytes())
    ]
    return _result("security", findings)


def _check_tests(root: Path, temp: Path, timeout: float) -> CheckResult:
    """Passes only with a complete report in which every test passed, and at least one ran."""
    names = [name for name, _ in _files(root)]
    report = temp / "report.xml"
    code, output = _run_pytest(root, temp, report, timeout)
    if code is None:
        message = f"The tests took longer than {timeout:g} seconds"
        return _result("tests", [Finding(key="tests:timeout", message=message)])
    cases = _read_report(report, names)
    if cases is None and code == 0:
        message = "pytest stopped before it wrote its report"
        return _result("tests", [Finding(key="tests:no-report", message=message)])
    if cases == []:
        return _result(
            "tests", [Finding(key="tests:none-collected", message="No tests were found")]
        )

    problems: dict[str, Finding] = {}
    for case in cases or []:
        if case.outcome != "passed":
            key = f"tests:{'skipped:' if case.outcome == 'skipped' else ''}{case.test}"
            message = _hide_temp(case.message, root, temp)
            problems.setdefault(key, Finding(key=key, message=message, location=case.test))
    if code and not problems:
        message = f"pytest failed:\n{_hide_temp(output, root, temp)[-2000:]}"
        problems["exit"] = Finding(key=f"tests:pytest-exit-{code}", message=message)
    return CheckResult(
        name="tests",
        passed=not problems,
        findings=list(problems.values()),
        evidence=[case.test for case in cases or [] if case.outcome == "passed"],
    )


def _hide_temp(text: str, root: Path, temp: Path) -> str:
    return text.replace(str(root), ".").replace(str(temp), "<temp>")


class _Case(NamedTuple):
    test: str
    outcome: str
    message: str


def _read_report(report: Path, names: list[str]) -> list[_Case] | None:
    """Every test in pytest's JUnit XML report. None if the report is missing or cut off."""
    if not report.is_file():
        return None
    try:
        xml = ElementTree.parse(report)  # noqa: S314 - only fails or fakes its own check
    except ElementTree.ParseError:
        return None
    # The report has "tests.test_x" where a test id has "tests/test_x.py".
    paths: dict[str, list[str]] = {}
    for name in names:
        paths.setdefault(name.removesuffix(".py").replace("/", "."), []).append(name)
    return [_read_case(case, paths) for case in xml.iter("testcase")]


def _read_case(case: ElementTree.Element, paths: Mapping[str, list[str]]) -> _Case:
    module, rest = case.get("classname", ""), [case.get("name", "")]
    if not module:  # a file that couldn't be loaded
        module, rest = rest[0], []
    while module not in paths and "." in module:
        module, _, inner = module.rpartition(".")
        rest.insert(0, inner)
    # Two files can look the same in the report. Then name neither, so nothing is proven.
    found = paths.get(module, [])
    test = "::".join([found[0] if len(found) == 1 else f"unclear: {module}", *rest])
    for outcome in ("error", "failure", "skipped"):
        problem = case.find(outcome)
        if problem is not None:
            message = problem.get("message") or "Failed"
            if message == "collection failure" and problem.text:
                message = problem.text.strip()[-2000:]
            return _Case(test, outcome, message)
    return _Case(test, "passed", "")


def _run_pytest(root: Path, temp: Path, report: Path, timeout: float) -> tuple[int | None, str]:
    """The exit code (None after a timeout) and the end of the output."""
    home = temp / "home"
    home.mkdir()
    log = temp / "pytest.log"
    # Our own settings, so the ones in the repo aren't read.
    settings = temp / "pytest.ini"
    settings.write_text("[pytest]\n")
    # -P keeps the current folder off the path, and importlib mode doesn't add test folders to it.
    command = [sys.executable, "-P", "-B", "-c", _PYTEST, str(root), "-vv", "--color=no"]
    command += ["-c", str(settings), f"--rootdir={root}", f"--junitxml={report}"]
    command += ["--import-mode=importlib", "-p", "no:cacheprovider"]
    with log.open("wb") as output:
        process = subprocess.Popen(  # noqa: S603 - fixed argument list, no shell
            command,
            cwd=root,
            # Nothing else is passed on, so credentials can't leak into the tested code.
            env={
                "PATH": os.environ.get("PATH", os.defpath),
                "HOME": str(home),
                "LANG": "C.UTF-8",
                # Package metadata in the repo could name a plugin.
                "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            },
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        code: int | None = None
        try:
            with suppress(subprocess.TimeoutExpired):
                code = process.wait(timeout)
        finally:
            # Also stops anything the tests left running.
            with suppress(ProcessLookupError, PermissionError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
    return code, log.read_bytes()[-200_000:].decode("utf-8", "replace")
