"""macOS Seatbelt profile for run_shell: read the workspace and system files, write only the
workspace, no network, and never the harness-lab repo (reference/, hidden_tests/, .env, ...)."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

SANDBOX_EXEC = "/usr/bin/sandbox-exec"

# Read-only system locations Python, pytest and the POSIX tools need.
SYSTEM_READ = (
    "/usr",
    "/bin",
    "/sbin",
    "/System",
    "/Library/Apple",
    "/private/etc",
    "/private/var/db/timezone",
    "/dev",
)
DEV_WRITE = ("/dev/null", "/dev/tty", "/dev/zero")


def available() -> bool:
    return sys.platform == "darwin" and shutil.which(SANDBOX_EXEC) is not None


def _q(path: Path | str) -> str:
    """A path as a quoted SBPL string. Seatbelt matches real paths, so resolve symlinks first."""
    real = str(Path(path).resolve())
    if '"' in real or "\\" in real:
        raise ValueError(f"unsupported character in sandbox path: {real}")
    return f'"{real}"'


def python_home(venv_dir: Path) -> Path | None:
    """The interpreter install a venv points to (from pyvenv.cfg), which the shell must read."""
    cfg = venv_dir / "pyvenv.cfg"
    if not cfg.exists():
        return None
    for line in cfg.read_text().splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "home":
            return Path(value.strip()).resolve().parent
    return None


def build_profile(workspace: Path, read_only: list[Path], deny: list[Path]) -> str:
    """deny default; allow reads of system paths + read_only + workspace; writes to the workspace
    only; no network. `deny` paths come last, so they win over every allow above them.
    The workspace's .git is always denied: the harness runs git on the host, so a hook or config
    written there by the agent would run outside the sandbox."""
    deny = [*deny, workspace / ".git"]
    reads = "\n  ".join(
        f"(subpath {_q(p)})" for p in [*map(Path, SYSTEM_READ), *read_only, workspace]
    )
    devs = " ".join(f'(literal "{d}")' for d in DEV_WRITE)
    denied = "\n  ".join(f"(subpath {_q(p)})" for p in deny)
    return f"""(version 1)
(deny default)
(allow process-fork)
(allow process-exec)
(allow signal (target same-sandbox))
(allow sysctl-read)
(allow file-read-metadata)
(allow file-read* (literal "/")
  {reads})
(allow file-write* (subpath {_q(workspace)}) {devs})
(deny network*)
(deny file-read* file-write*
  {denied})
"""


def wrap(profile: Path, command: str) -> list[str]:
    return [SANDBOX_EXEC, "-f", str(profile), "/bin/sh", "-c", command]
