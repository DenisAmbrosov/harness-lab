"""run_shell inside the macOS sandbox: no repo reads, no network, writes only in the workspace."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from harness.cli import REPO_ROOT
from harness.core import sandbox
from harness.core.config import ShellConfig
from harness.core.tools import Tools
from harness.core.workspace import create_workspace, make_shell_venv

pytestmark = pytest.mark.skipif(not sandbox.available(), reason="needs macOS sandbox-exec")


@pytest.fixture(scope="module")
def shell(tmp_path_factory: pytest.TempPathFactory) -> tuple[Tools, Path, Path]:
    """A sandboxed shell over a real workspace, plus a fake repo with a .env to steal."""
    if shutil.which("uv") is None:
        pytest.skip("needs uv to build the shell venv")
    root = tmp_path_factory.mktemp("sandbox")
    fake_repo = root / "fake-repo"
    (fake_repo / "hidden_tests").mkdir(parents=True)
    (fake_repo / ".env").write_text("OPENROUTER_API_KEY=sk-fake\n")
    (fake_repo / "hidden_tests" / "test_secret.py").write_text("SECRET = 1\n")
    workspace = root / "run" / "workspace"
    create_workspace(REPO_ROOT, workspace)
    (workspace / "visible_tests" / "test_probe.py").write_text(
        "def test_probe():\n    assert 1 + 1 == 2\n"
    )
    venv = root / "run" / "venv"
    venv_bin = make_shell_venv(venv)
    python = sandbox.python_home(venv)
    read_only = [venv, *([python] if python else [])]
    profile = root / "sandbox.sb"
    profile.write_text(sandbox.build_profile(workspace, read_only, deny=[REPO_ROOT, fake_repo]))
    return Tools(workspace, ShellConfig(), venv_bin, profile), fake_repo, root


def _run(tools: Tools, command: str) -> tuple[bool, str]:
    res = tools.call("run_shell", json.dumps({"command": command}))
    return res.ok, res.output


def test_pytest_runs_in_the_workspace(shell: tuple[Tools, Path, Path]) -> None:
    ok, out = _run(shell[0], "python -m pytest -q visible_tests/test_probe.py")
    assert ok and "1 passed" in out, out


def test_writes_inside_the_workspace_work(shell: tuple[Tools, Path, Path]) -> None:
    ok, out = _run(shell[0], "mkdir -p scratch && echo x > scratch/a.txt && cat scratch/a.txt")
    assert ok and "x" in out, out


@pytest.mark.parametrize(
    "command",
    [
        "cat {repo}/pyproject.toml",
        "ls {repo}/hidden_tests",
        "ls {repo}/reference/city",
        "cat {repo}/crosscheck/engine_b/city.py",
        "ls {repo}/experiment",
        "cat {fake}/.env",
        "ls {fake}/hidden_tests",
        "cd {repo} && ls",
    ],
)
def test_repo_is_unreadable(shell: tuple[Tools, Path, Path], command: str) -> None:
    tools, fake, _ = shell
    ok, out = _run(tools, command.format(repo=REPO_ROOT, fake=fake))
    assert not ok and "Operation not permitted" in out, out


def test_repo_env_is_unreadable(shell: tuple[Tools, Path, Path]) -> None:
    ok, out = _run(shell[0], f"cat {REPO_ROOT}/.env")
    assert not ok and "sk-" not in out, out


def test_reference_engine_cannot_be_imported(shell: tuple[Tools, Path, Path]) -> None:
    ok, out = _run(shell[0], f"PYTHONPATH={REPO_ROOT}/reference python -c 'from city import City'")
    assert not ok and ("ModuleNotFoundError" in out or "ImportError" in out), out


@pytest.mark.parametrize(
    "command",
    [
        "curl -sS -m 5 https://example.com",
        "curl -sS -m 5 http://1.1.1.1",
        "python -c \"import socket; socket.create_connection(('1.1.1.1', 443), 3)\"",
    ],
)
def test_no_network(shell: tuple[Tools, Path, Path], command: str) -> None:
    ok, out = _run(shell[0], command)
    assert not ok, out


def test_no_writes_outside_the_workspace(shell: tuple[Tools, Path, Path]) -> None:
    _, _, root = shell
    ok, out = _run(shell[0], f"echo x > {root}/outside.txt")
    assert not ok and not (root / "outside.txt").exists(), out


def test_home_is_unreadable(shell: tuple[Tools, Path, Path]) -> None:
    ok, out = _run(shell[0], f"ls {Path.home()}")
    assert not ok and "Operation not permitted" in out, out


def test_workspace_git_is_off_limits(shell: tuple[Tools, Path, Path]) -> None:
    """The harness runs git on the host, so the agent may not touch .git from its shell."""
    tools = shell[0]
    ok, out = _run(tools, "echo x > .git/hooks/pre-commit")
    assert not ok and not (tools.workspace / ".git" / "hooks" / "pre-commit").exists(), out
    ok, out = _run(tools, "echo '[core]' >> .git/config")
    assert not ok, out
