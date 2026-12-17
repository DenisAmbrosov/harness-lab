"""The four tools the agent gets: read_file, write_file, list_dir, run_shell."""

from __future__ import annotations

import json
import os
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from harness.core import sandbox
from harness.core.config import ShellConfig

SAFE_PATH = "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"


def _schema(name: str, description: str, **params: str) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {p: {"type": "string", "description": d} for p, d in params.items()},
                "required": list(params),
            },
        },
    }


TOOL_SCHEMAS = [
    _schema("read_file", "Read a text file.", path="Path relative to the workspace."),
    _schema(
        "write_file",
        "Create or overwrite a text file.",
        path="Path relative to the workspace.",
        content="Full file content.",
    ),
    _schema("list_dir", "List a directory.", path="Path relative to the workspace."),
    _schema(
        "run_shell",
        "Run a shell command in the workspace (timeout 120 s, output truncated).",
        command="The command.",
    ),
]

# Step 5's verifier only: its verdict. The verifier's loop handles the call (Tools never runs it).
VERDICT_TOOL = "submit_verdict"
VERDICT_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": VERDICT_TOOL,
        "description": "Give your verdict on the work. Ends the verification.",
        "parameters": {
            "type": "object",
            "properties": {
                "approve": {"type": "boolean", "description": "true: the work is correct."},
                "findings": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Short findings, one per item.",
                },
            },
            "required": ["approve", "findings"],
        },
    },
}
VERIFIER_TOOL_SCHEMAS = [*TOOL_SCHEMAS, VERDICT_SCHEMA]


def shell_env(workspace: Path, extra_path: Path | None = None) -> dict[str, str]:
    """Minimal environment: no API keys, no repo venv, no PYTHONPATH."""
    path = f"{extra_path}:{SAFE_PATH}" if extra_path else SAFE_PATH
    return {
        "PATH": path,
        "HOME": str(workspace),
        "LANG": "en_US.UTF-8",
        "TMPDIR": str(workspace / ".tmp"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }


# Arguments a tool may omit. Every other parameter in its schema is required.
OPTIONAL_ARGS = {"list_dir": {"path"}}
PARAMS = {
    s["function"]["name"]: list(s["function"]["parameters"]["properties"]) for s in TOOL_SCHEMAS
}


def _spellings(path: Path) -> list[str]:
    """A resolved path and, on macOS, its /private-less twin (/var/... and /private/var/...)."""
    text = str(path)
    if text.startswith("/private/"):
        return [text, text.removeprefix("/private")]
    return [text]


def path_replacements(workspace: Path, home: Path) -> list[tuple[str, str]]:
    """Host paths and what the agent sees instead, longest first: the workspace becomes `.`,
    the run folder around it (venv) `..`, the host home `~`. Output never shows the username."""
    pairs = [(workspace, "."), (workspace.parent, ".."), (home, "~")]
    out = [(s, short) for path, short in pairs for s in _spellings(path)]
    return sorted(out, key=lambda pair: len(pair[0]), reverse=True)


def relative_paths(text: str, replacements: list[tuple[str, str]]) -> str:
    """`/Users/x/harness-runs/n/workspace/city/a.py` -> `city/a.py`; bare workspace -> `.`."""
    for host, short in replacements:
        if short == ".":
            text = text.replace(host + "/", "")
        text = text.replace(host, short)
    return text


@dataclass
class ToolResult:
    output: str
    ok: bool
    arg_error: bool = False  # the call was refused before running: bad JSON or a missing argument


def check_args(name: str, arguments: str) -> tuple[dict[str, Any], ToolResult | None]:
    """Parse and check tool arguments. Returns (args, None) or ({}, a plain refusal message)."""
    try:
        args = json.loads(arguments or "{}")
    except json.JSONDecodeError as exc:
        reason = f"{exc.msg} (character {exc.pos})"
        msg = f"The tool arguments were not valid JSON: {reason}. Nothing was executed."
        return {}, ToolResult(msg, False, arg_error=True)
    if not isinstance(args, dict):
        msg = "The tool arguments must be a JSON object. Nothing was executed."
        return {}, ToolResult(msg, False, arg_error=True)
    for param in PARAMS.get(name, []):
        optional = param in OPTIONAL_ARGS.get(name, set())
        if (param not in args and not optional) or (
            param in args and not isinstance(args[param], str)
        ):
            msg = f"{name} needs a string argument `{param}`. Nothing was executed."
            return {}, ToolResult(msg, False, arg_error=True)
    return args, None


class Tools:
    def __init__(
        self,
        workspace: Path,
        shell: ShellConfig,
        venv_bin: Path | None = None,
        sandbox_profile: Path | None = None,
    ) -> None:
        self.workspace = workspace.resolve()
        self.shell = shell
        self.env = shell_env(self.workspace, venv_bin.resolve() if venv_bin else None)
        # None: unsandboxed (tests, non-macOS). Absolute, since the shell runs in the workspace.
        self.sandbox_profile = sandbox_profile.resolve() if sandbox_profile else None
        self.replacements = path_replacements(self.workspace, Path.home().resolve())

    def _resolve(self, path: str) -> Path:
        """File tools stay inside the workspace. run_shell is confined by the sandbox profile."""
        target = (self.workspace / path).resolve()
        if not target.is_relative_to(self.workspace):
            raise PermissionError(f"path outside the workspace: {path}")
        if ".git" in target.relative_to(self.workspace).parts:
            raise PermissionError(f"the harness owns .git: {path}")
        return target

    def _truncate(self, text: str) -> str:
        limit = self.shell.max_output_chars
        if len(text) <= limit:
            return text
        return text[:limit] + f"\n[truncated {len(text) - limit} chars]"

    def call(self, name: str, arguments: str) -> ToolResult:
        """Run one tool. Shell output and error text show workspace-relative paths, never the
        host path; read_file returns the file exactly as written."""
        res = self._call(name, arguments)
        if name != "read_file" or not res.ok:
            res.output = relative_paths(res.output, self.replacements)
        return res

    def _call(self, name: str, arguments: str) -> ToolResult:
        if name not in PARAMS:
            return ToolResult(f"unknown tool: {name}", False)
        args, refused = check_args(name, arguments)
        if refused:
            return refused
        try:
            if name == "read_file":
                return ToolResult(self._truncate(self._resolve(args["path"]).read_text()), True)
            if name == "write_file":
                target = self._resolve(args["path"])
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(args["content"])
                return ToolResult(f"wrote {len(args['content'])} chars to {args['path']}", True)
            if name == "list_dir":
                target = self._resolve(args.get("path", "."))
                names = sorted(p.name + ("/" if p.is_dir() else "") for p in target.iterdir())
                return ToolResult("\n".join(n for n in names if n != ".git/"), True)
            if name == "run_shell":
                return self.run_shell(args["command"])
            return ToolResult(f"unknown tool: {name}", False)  # pragma: no cover
        except Exception as exc:  # the agent sees the error and can react; the run goes on
            return ToolResult(f"error: {type(exc).__name__}: {exc}", False)

    def run_shell(self, command: str) -> ToolResult:
        (self.workspace / ".tmp").mkdir(exist_ok=True)
        args: str | list[str] = command
        if self.sandbox_profile:
            args = sandbox.wrap(self.sandbox_profile, command)
        proc = subprocess.Popen(
            args,
            shell=not self.sandbox_profile,
            cwd=self.workspace,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,  # own process group, so a timeout kills children too
        )
        try:
            out, _ = proc.communicate(timeout=self.shell.timeout_s)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            out, _ = proc.communicate()
            return ToolResult(
                self._truncate(out + f"\n[timeout after {self.shell.timeout_s}s]"), False
            )
        return ToolResult(
            self._truncate(f"{out}\n[exit code {proc.returncode}]"), proc.returncode == 0
        )
