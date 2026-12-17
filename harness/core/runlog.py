"""Run logs: calls.jsonl, tools.jsonl, summary.json under runs/<run_name>/."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LOG_TEXT_CHARS = 2_000  # tool args/outputs are cut to this in tools.jsonl


def clip(text: str, limit: int = LOG_TEXT_CHARS) -> str:
    return text if len(text) <= limit else text[:limit] + f"...[+{len(text) - limit} chars]"


class RunLog:
    def __init__(self, run_dir: Path, role: str | None = None) -> None:
        self.run_dir = run_dir
        self.role = role  # set on a tagged log: every row it writes carries "role"
        self.calls_path = run_dir / "calls.jsonl"
        self.tools_path = run_dir / "tools.jsonl"
        self.summary_path = run_dir / "summary.json"

    def tagged(self, role: str) -> RunLog:
        """The same log files, with "role": role on every row (e.g. the verifier's calls)."""
        return RunLog(self.run_dir, role)

    def _append(self, path: Path, row: dict[str, Any]) -> None:
        if self.role:
            row = {"role": self.role, **row}
        with path.open("a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def call(self, row: dict[str, Any]) -> None:
        self._append(self.calls_path, row)

    def tool(self, row: dict[str, Any]) -> None:
        self._append(self.tools_path, row)

    def summary(self, data: dict[str, Any]) -> None:
        self.summary_path.write_text(json.dumps(data, indent=2) + "\n")
