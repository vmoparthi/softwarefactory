"""Places to run code that an agent wrote."""

import subprocess
import tarfile
import tempfile
from collections.abc import Sequence
from contextlib import suppress
from hashlib import sha256
from importlib.resources import as_file, files
from pathlib import Path
from threading import Event, Timer
from typing import IO
from uuid import uuid4

from pydantic import ValidationError
from sf_core_sdk.interfaces import SandboxRun, SandboxUnavailable

from sf_providers_local.run_tests import run_tests

MAX_RESULT = 40_000_000  # bytes
START_SECONDS = 60
BUILD_SECONDS = 900
COMMAND_SECONDS = 30

_PROXIES = ("http_proxy", "https_proxy", "ftp_proxy", "all_proxy", "no_proxy")

LIMITS = (
    "--network=none",
    "--read-only",
    # The only place it can write. In memory, and gone afterwards.
    "--tmpfs=/tmp:rw,nosuid,nodev,size=512m,mode=1777",
    "--user=65534:65534",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
    "--memory=1g",
    "--memory-swap=1g",
    "--cpus=2",
    "--pids-limit=256",
    "--ulimit=nofile=1024:1024",
    "--ulimit=core=0",
    "--hostname=sandbox",
    "--log-driver=none",
    "--init",
    "--pull=never",
    # Docker copies proxy settings from the user's config, and those can hold a password.
    *(f"--env={name}=" for proxy in _PROXIES for name in (proxy, proxy.upper())),
)


class NoSandbox:
    """Implements Sandbox, without the protection.

    WARNING: the code has your user's access to files and the network. Only for prepared code,
    such as the fake model's.
    """

    isolated = False

    def run_tests(self, code: Path, timeout_seconds: float) -> SandboxRun:
        with tempfile.TemporaryDirectory(prefix="sf-tests-") as name:
            result = run_tests(code, Path(name).resolve(), timeout_seconds)
        return SandboxRun.model_validate(result)


class DockerSandbox:
    """Implements Sandbox with a new container for each run.

    The container has no network, no access to this computer's files, and limits on memory,
    processor use and processes. The code goes in, and one bounded result comes out.
    """

    isolated = True

    def __init__(self) -> None:
        self._image: str | None = None

    def prepare(self) -> str:
        """Build the image if it isn't here yet. Only this step uses the network."""
        if self._image is None:
            with as_file(files("sf_providers_local") / "sandbox_image") as folder:
                recipe = sorted(path for path in folder.iterdir() if path.is_file())
                version = sha256(b"\0".join(path.read_bytes() for path in recipe)).hexdigest()
                image = f"softwarefactory-sandbox:{version[:16]}"
                _docker("version", problem="Docker isn't running")
                try:
                    _docker("image", "inspect", image)
                except SandboxUnavailable:
                    _docker("build", "--quiet", "--tag", image, str(folder), timeout=BUILD_SECONDS)
            self._image = image
        return self._image

    def run_tests(self, code: Path, timeout_seconds: float) -> SandboxRun:
        image = self.prepare()
        name = f"sf-sandbox-{uuid4().hex}"
        script = (files("sf_providers_local") / "run_tests.py").read_text()
        command = ["docker", "run", "--rm", "--interactive", f"--name={name}", *LIMITS]
        # Without stderr attached, the code can't fill our disk through it.
        command += ["--attach=stdin", "--attach=stdout", "--entrypoint=python", image]
        command += ["-I", "-c", script, str(timeout_seconds)]
        late = Event()

        with tempfile.TemporaryFile() as archive, tempfile.TemporaryFile() as errors:
            _pack(code, archive)
            process = subprocess.Popen(  # noqa: S603 - argument list, no shell
                command, stdin=archive, stdout=subprocess.PIPE, stderr=errors
            )

            def stop() -> None:
                with suppress(SandboxUnavailable):
                    _docker("rm", "--force", name)
                process.kill()

            def too_late() -> None:
                late.set()
                stop()

            # The sandbox stops slow tests itself. This is for when the code stops the sandbox
            # from doing that.
            timer = Timer(timeout_seconds + START_SECONDS, too_late)
            timer.start()
            try:
                assert process.stdout  # noqa: S101 - it is a pipe
                result = process.stdout.read(MAX_RESULT + 1)
                if len(result) <= MAX_RESULT:
                    with suppress(subprocess.TimeoutExpired):
                        process.wait(COMMAND_SECONDS)
            finally:
                timer.cancel()
                stop()
                exit_code = process.wait()
                assert process.stdout  # noqa: S101 - it is a pipe
                process.stdout.close()
            errors.seek(0)
            message = errors.read(2000).decode("utf-8", "replace").strip()

        if late.is_set():
            return SandboxRun(exit_code=None, output="", report=None)
        if exit_code in (125, 126, 127) and not result:  # Docker's own errors
            raise SandboxUnavailable(f"Docker couldn't start the sandbox: {message}")
        try:
            return SandboxRun.model_validate_json(result)
        except ValidationError:
            # The code broke out of pytest, used too much memory or printed too much.
            stopped = f"The sandbox stopped without a result (exit code {exit_code})"
            return SandboxRun(exit_code=exit_code or 1, output=stopped, report=None)


def _pack(folder: Path, archive: IO[bytes]) -> None:
    def anonymous(entry: tarfile.TarInfo) -> tarfile.TarInfo:
        entry.uid = entry.gid = 0
        entry.uname = entry.gname = ""
        return entry

    with tarfile.open(fileobj=archive, mode="w") as tar:
        tar.add(folder, arcname=".", filter=anonymous)
    archive.seek(0)


def _docker(*args: str, timeout: float = COMMAND_SECONDS, problem: str = "Docker failed") -> None:
    command: Sequence[str] = ["docker", *args]
    try:
        done = subprocess.run(  # noqa: S603 - argument list, no shell
            command, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, check=False
        )
    except FileNotFoundError:
        raise SandboxUnavailable("Docker isn't installed") from None
    except subprocess.TimeoutExpired:
        raise SandboxUnavailable(f"Docker didn't answer in {timeout:g} seconds") from None
    if done.returncode:
        reason = done.stderr.decode("utf-8", "replace").strip()[-2000:]
        raise SandboxUnavailable(f"{problem}: {reason}")
