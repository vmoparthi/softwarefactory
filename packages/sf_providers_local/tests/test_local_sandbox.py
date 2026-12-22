"""What code in the sandbox can't do. The normal checks run in it in test_local_workspace.py."""

import os
import subprocess
from pathlib import Path

import pytest
from sf_core_sdk.interfaces import SandboxUnavailable
from sf_providers_local import sandbox as module
from sf_providers_local.sandbox import DockerSandbox


@pytest.fixture
def docker() -> DockerSandbox:
    """Skipped where Docker is missing, but never in CI."""
    sandbox = DockerSandbox()
    try:
        sandbox.prepare()
    except SandboxUnavailable as error:
        if os.environ.get("CI"):
            raise
        pytest.skip(str(error))
    return sandbox


def write(folder: Path, body: str) -> Path:
    code = folder / "code"
    code.mkdir()
    lines = "".join(f"    {line}\n" for line in body.splitlines())
    (code / "test_x.py").write_text(f"def test_x():\n{lines}")
    return code


BLOCKED = {
    "network": """
import socket, pytest
assert [name for _, name in socket.if_nameindex()
        if open(f'/sys/class/net/{name}/operstate').read().strip() == 'up'] == []
with pytest.raises(OSError):
    socket.create_connection(('1.1.1.1', 443), timeout=5)
with pytest.raises(OSError):
    socket.getaddrinfo('example.com', 443)
""",
    "user": """
import os
assert (os.getuid(), os.getgid(), os.getgroups()) in [(65534, 65534, []), (65534, 65534, [65534])]
status = dict(line.split(':', 1) for line in open('/proc/self/status') if ':' in line)
assert int(status['CapEff'], 16) == int(status['CapBnd'], 16) == 0
assert status['NoNewPrivs'].strip() == '1'
assert status['Seccomp'].strip() == '2'
""",
    "files": """
import os, pytest
for path in ('/evil', '/usr/evil', '/home/evil', '/var/tmp/evil', '/etc/evil'):
    with pytest.raises(OSError):
        open(path, 'w')
assert not os.path.exists('/var/run/docker.sock')
kinds = {line.split()[2] for line in open('/proc/mounts')}
assert not kinds & {'virtiofs', 'fuse.sshfs', '9p', 'fuse.grpcfuse', 'fakeowner'}
""",
    "disk": """
import os, pytest
with pytest.raises(OSError):
    with open('/tmp/big', 'wb') as file:
        for _ in range(600):
            file.write(bytes(1024 * 1024))
os.remove('/tmp/big')  # pytest needs room for its report
""",
    "processes": """
import subprocess, pytest
children = []
with pytest.raises(OSError):
    for _ in range(400):
        children.append(subprocess.Popen(['sleep', '20']))
for child in children:
    child.kill()
""",
}


@pytest.mark.parametrize("what", BLOCKED)
def test_the_sandbox_blocks(docker: DockerSandbox, tmp_path: Path, what: str) -> None:
    result = docker.run_tests(write(tmp_path, BLOCKED[what]), 60)
    assert result.exit_code == 0, result.output


def test_the_environment_holds_nothing_of_ours(
    docker: DockerSandbox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "not-a-real-secret")
    monkeypatch.setenv("HTTPS_PROXY", "http://user:not-a-real-secret@proxy")
    body = """
import glob
for path in glob.glob('/proc/[0-9]*/environ'):
    assert b'not-a-real' + b'-secret' not in open(path, 'rb').read()
"""
    result = docker.run_tests(write(tmp_path, body), 60)
    assert result.exit_code == 0, result.output


@pytest.mark.parametrize(
    "body",
    [
        "x = []\nwhile True: x.append(bytearray(10_000_000))",  # memory
        "import os, signal\nos.kill(os.getppid(), signal.SIGKILL)",  # stops our script
        "import os\nopen(f'/proc/{os.getppid()}/fd/1', 'w').write('{}')\n"
        "os.kill(os.getppid(), 9)",  # a result of its own that makes no sense
    ],
)
def test_breaking_the_run_never_passes(docker: DockerSandbox, tmp_path: Path, body: str) -> None:
    result = docker.run_tests(write(tmp_path, body), 60)
    assert result.exit_code
    assert result.report is None or "<failure" in result.report


def test_a_flood_of_output_is_cut_off(
    docker: DockerSandbox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "MAX_RESULT", 1_000_000)
    body = "import os\nout = open(f'/proc/{os.getppid()}/fd/1', 'w')\n"
    body += "while True: out.write('x' * 9999)"
    result = docker.run_tests(write(tmp_path, body), 60)
    assert result.exit_code and result.report is None


def test_a_sandbox_that_does_not_stop_itself_is_stopped(
    docker: DockerSandbox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "START_SECONDS", 3)
    body = "import os, signal, time\nos.kill(os.getppid(), signal.SIGSTOP)\ntime.sleep(60)"
    result = docker.run_tests(write(tmp_path, body), 2)
    assert result.exit_code is None
    names = ["docker", "ps", "--all", "--format={{.Names}} {{.Status}}"]
    listed = subprocess.run(names, capture_output=True, text=True, check=True).stdout
    # Other tests may be running theirs at the same time, but none this old.
    assert not [line for line in listed.splitlines() if "sf-sandbox-" in line and "minute" in line]


def test_missing_docker_is_an_error_not_a_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(SandboxUnavailable, match="isn't installed"):
        DockerSandbox().run_tests(write(tmp_path, "pass"), 5)
