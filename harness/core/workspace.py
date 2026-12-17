"""The agent's workspace: spec/ (without reviews and changes) and visible_tests/, in its own git
repo. Change requests reach it later, one at a time (harness/core/stages.py). With
task.visible_tests false the workspace gets spec/ only, and visible_tests/ never enters it.

With task.mode vague the workspace gets the repo's spec_vague/ only: BRIEF.md at the top and
the rest (the interface and the main map) under spec_vague/. spec/ never enters it."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

ALLOWED_SOURCES = ("spec", "visible_tests")
VAGUE = "spec_vague"  # the vague task's folder, in the repo and in the workspace
BRIEF = "BRIEF.md"  # lives in spec_vague/ in the repo, at the workspace top
EXCLUDED_FROM_SPEC = ("reviews", "changes")  # changes/: released one at a time
FORBIDDEN = frozenset({"hidden_tests", "reference", "stages", "crosscheck", "experiment", ".env"})
TICKET = re.compile(r"CR(\d+)(\.md|-.*)$")  # a change request file: CR3.md, CR3-example.json

# Stops pytest from walking up into the repo's pyproject.toml, whose pythonpath points at
# reference/ (that would hand the agent our engine).
PYTEST_INI = "[pytest]\n"
GITIGNORE = "__pycache__/\n*.pyc\n.pytest_cache/\n.tmp/\n.cache/\n"


def _ignore(directory: str, names: list[str]) -> set[str]:
    ignored = {n for n in names if n in FORBIDDEN or n == "__pycache__"}
    if Path(directory).name == "spec":
        ignored |= {n for n in names if n in EXCLUDED_FROM_SPEC}
    return ignored


def sources(visible_tests: bool = True) -> tuple[str, ...]:
    """The repo folders a workspace starts with."""
    return ALLOWED_SOURCES if visible_tests else ("spec",)


def assert_isolated(
    workspace: Path,
    fresh: bool = False,
    released: int = 0,
    visible_tests: bool = True,
    mode: str = "spec",
) -> None:
    """Fail loudly if anything forbidden is in the workspace.

    fresh=True (right after the copy) also requires that only the allowed sources exist.
    released: change requests released so far; files of a later one in spec/changes/ fail.
    visible_tests=False: a top-level visible_tests/ fails too.
    mode="vague": a top-level spec/ or visible_tests/ fails too (the rules and the tests).
    """
    vague = mode == "vague"
    sources_top = (BRIEF, VAGUE) if vague else sources(visible_tests)
    allowed_top = {*sources_top, ".git", ".gitignore", "pytest.ini"}
    for path in workspace.rglob("*"):
        rel = path.relative_to(workspace)
        if FORBIDDEN.intersection(rel.parts):
            raise AssertionError(f"forbidden path in workspace: {rel}")
        if vague and rel.parts[0] in ("spec", "visible_tests"):
            raise AssertionError(f"{rel.parts[0]} in a vague-task workspace: {rel}")
        if not visible_tests and rel.parts[0] == "visible_tests":
            raise AssertionError(f"visible_tests in a no-tests workspace: {rel}")
        if rel.parts[:2] == ("spec", "reviews"):
            raise AssertionError(f"spec/reviews leaked into workspace: {rel}")
        ticket = TICKET.match(rel.name) if rel.parts[:2] == ("spec", "changes") else None
        if ticket and int(ticket.group(1)) > released:
            raise AssertionError(f"unreleased change request in workspace: {rel}")
        if fresh and rel.parts[0] not in allowed_top:
            raise AssertionError(f"unexpected path in fresh workspace: {rel}")


# The workspace holds model-written files. Git on the host must not run anything from it: no hooks,
# no fsmonitor, no global or system config, and none of the harness's environment (API keys).
GIT_SAFE = [
    "-c", "user.name=harness", "-c", "user.email=harness@localhost",
    "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
]  # fmt: skip


def git_env() -> dict[str, str]:
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": "/nonexistent",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "LANG": "C",
    }


def git(workspace: Path, *args: str) -> str:
    if (workspace / ".git").is_symlink():
        raise PermissionError(f"{workspace}/.git is a symlink")
    out = subprocess.run(
        ["git", *GIT_SAFE, *args],
        cwd=workspace,
        env=git_env(),
        check=True,
        capture_output=True,
        text=True,
    )
    return out.stdout.strip()


def create_workspace(
    repo_root: Path, workspace: Path, visible_tests: bool = True, mode: str = "spec"
) -> str:
    """Copy the allowed sources, check isolation, make the base commit. Returns its sha.
    visible_tests=False: spec/ only. mode="vague": spec_vague/ only, its BRIEF.md at the top."""
    if workspace.exists():
        raise FileExistsError(f"workspace already exists: {workspace}")
    workspace.mkdir(parents=True)
    if mode == "vague":
        _copy_vague(repo_root / VAGUE, workspace)
        base = "base: brief and interface"
    else:
        for name in sources(visible_tests):
            assert name not in FORBIDDEN
            src = repo_root / name
            if src.exists():
                shutil.copytree(src, workspace / name, ignore=_ignore)
        base = "base: spec and visible_tests" if visible_tests else "base: spec"
    if not (workspace / "pytest.ini").exists():
        (workspace / "pytest.ini").write_text(PYTEST_INI)
    (workspace / ".gitignore").write_text(GITIGNORE)
    git(workspace, "init", "-q", "-b", "main")
    assert_isolated(workspace, fresh=True, visible_tests=visible_tests, mode=mode)
    git(workspace, "add", "-A")
    git(workspace, "commit", "-q", "-m", base)
    return git(workspace, "rev-parse", "HEAD")


def _copy_vague(src: Path, workspace: Path) -> None:
    """spec_vague/BRIEF.md to the workspace top, everything else to workspace/spec_vague/."""
    if not (src / BRIEF).is_file():
        raise FileNotFoundError(f"no {BRIEF} in {src}")
    shutil.copy2(src / BRIEF, workspace / BRIEF)
    brief_only = {BRIEF}

    def ignore(directory: str, names: list[str]) -> set[str]:
        top = Path(directory) == src
        return _ignore(directory, names) | (brief_only & set(names) if top else set())

    shutil.copytree(src, workspace / VAGUE, ignore=ignore)


CARRY_OVER_SKIP = {".git", ".verify", ".tmp", ".cache", ".pytest_cache", "__pycache__"}


def continue_workspace(workspace: Path, source: Path, seed: Path | None = None) -> str:
    """Vague task: carry an earlier run's work into a fresh workspace (made by create_workspace
    with mode="vague"). Copies `source`'s files except git and scratch folders, then overlays
    the files of `seed` (a repo folder, e.g. a PROGRESS.md), checks isolation and commits.
    Returns the new commit's sha."""
    if not source.is_dir():
        raise FileNotFoundError(f"no workspace to continue from: {source}")

    def ignore(directory: str, names: list[str]) -> set[str]:
        return {n for n in names if n in CARRY_OVER_SKIP} | _ignore(directory, names)

    shutil.copytree(source, workspace, ignore=ignore, dirs_exist_ok=True)
    if seed is not None:
        shutil.copytree(seed, workspace, ignore=_ignore, dirs_exist_ok=True)
    assert_isolated(workspace, mode="vague")
    git(workspace, "add", "-A")
    git(workspace, "commit", "-q", "-m", f"base: continued from {source.parent.name}")
    return git(workspace, "rev-parse", "HEAD")


def commit_if_changed(workspace: Path, message: str) -> str | None:
    """Commit everything the agent changed. Returns the new sha, or None if nothing changed."""
    git(workspace, "add", "-A")
    if not git(workspace, "status", "--porcelain"):
        return None
    git(workspace, "commit", "-q", "-m", message)
    return git(workspace, "rev-parse", "HEAD")


def make_shell_venv(venv_dir: Path) -> Path:
    """A venv with only pytest, outside the workspace. Never the repo's venv (it has reference/)."""
    subprocess.run(["uv", "venv", "-q", "--python", "3.12", str(venv_dir)], check=True)
    subprocess.run(
        ["uv", "pip", "install", "-q", "--python", str(venv_dir / "bin" / "python"), "pytest"],
        check=True,
    )
    return venv_dir / "bin"
