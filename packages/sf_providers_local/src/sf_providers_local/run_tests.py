"""Runs pytest on a folder of code. This file is also sent into the Docker sandbox.

So it uses only the standard library. In the sandbox it reads the code as a tar file from
standard input, and prints one JSON object with the fields of SandboxRun.
"""

import json
import os
import signal
import subprocess
import sys
import tarfile
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import Any

MAX_OUTPUT = 200_000
MAX_REPORT = 5_000_000

# The repo comes last on the path, so its files can't replace pytest or the standard library.
_PYTEST = "import sys, pytest; sys.path.append(sys.argv[1]); sys.exit(pytest.main(sys.argv[2:]))"


def run_tests(code: Path, temp: Path, timeout: float) -> dict[str, Any]:
    """`temp` is an empty folder outside `code`. The exit code is None after a timeout."""
    home = temp / "home"
    home.mkdir()
    log = temp / "pytest.log"
    report = temp / "report.xml"
    # Our own settings, so the ones in the repo aren't read.
    settings = temp / "pytest.ini"
    settings.write_text("[pytest]\n")
    # -P keeps the current folder off the path, and importlib mode doesn't add test folders to it.
    command = [sys.executable, "-P", "-B", "-c", _PYTEST, str(code), "-vv", "--color=no"]
    command += ["-c", str(settings), f"--rootdir={code}", f"--junitxml={report}"]
    command += ["--import-mode=importlib", "-p", "no:cacheprovider"]
    with log.open("wb") as output:
        process = subprocess.Popen(  # noqa: S603 - fixed argument list, no shell
            command,
            cwd=code,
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
        exit_code: int | None = None
        try:
            with suppress(subprocess.TimeoutExpired):
                exit_code = process.wait(timeout)
        finally:
            # Also stops anything the tests left running.
            with suppress(ProcessLookupError, PermissionError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()

    def read(path: Path, start: int) -> str:
        with path.open("rb") as file:
            file.seek(start)
            text = file.read(max(MAX_OUTPUT, MAX_REPORT)).decode("utf-8", "replace")
        return text.replace(str(code), ".").replace(str(temp), "<temp>")

    complete = report.is_file() and report.stat().st_size <= MAX_REPORT
    return {
        "exit_code": exit_code,
        "output": read(log, max(0, log.stat().st_size - MAX_OUTPUT)),
        "report": read(report, 0) if complete else None,
    }


def main() -> None:
    temp = Path(tempfile.mkdtemp()).resolve()
    code = temp / "code"
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as archive:
        # Links may point anywhere: there is nothing in the sandbox worth reaching.
        archive.extractall(code, filter="fully_trusted")  # noqa: S202
    print(json.dumps(run_tests(code, temp, float(sys.argv[1]))))


if __name__ == "__main__":
    main()
