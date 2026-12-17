"""Run config: one YAML file under harness/configs/<task>/ describes a run."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class ModelConfig:
    id: str
    provider_order: list[str]  # OpenRouter provider slugs, tried in this order
    allow_fallbacks: bool = False  # pinned: never route to a provider outside provider_order
    temperature: float = 0.0
    max_tokens: int = 8192  # per call
    # Send cache_control breakpoints (model.py). None: only for Anthropic models, as before.
    cache_control: bool | None = None


@dataclass(frozen=True)
class Caps:
    max_spend_usd: float = 3.00
    max_turns: int = 200
    max_wall_minutes: float = 120.0


@dataclass(frozen=True)
class ContextConfig:
    max_tokens: int = 64_000  # drop-oldest truncation above this, in the model's own tokens
    chars_per_token: float = 4.0  # estimate chars / 4, scaled by the real count (context.py)
    reset_at_fraction: float = 0.75  # step 4+: reset with a handoff above this share of max


@dataclass(frozen=True)
class ShellConfig:
    timeout_s: float = 120.0
    max_output_chars: int = 8_000
    python_venv: bool = True  # give the shell its own venv with pytest (never the repo's venv)
    sandbox: bool = True  # macOS sandbox-exec: no repo reads, writes only in the workspace, no net


@dataclass(frozen=True)
class VerifierConfig:
    max_turns: int = 25  # step 5: model calls per verification (they also count toward caps)


@dataclass(frozen=True)
class PlannerConfig:
    max_turns: int = 30  # vague task, V2 on: model calls to write SPEC.md (inside the caps)


TASK_MODES = ("spec", "vague")


@dataclass(frozen=True)
class TaskConfig:
    # False: the workspace never gets visible_tests/ (no stage's tests); a stop releases the
    # next change request without running tests. Step 1 only in the spec task.
    visible_tests: bool = True
    # "spec": the exact spec/ and its change requests. "vague": a one-paragraph brief and the
    # interface only (spec_vague/), no rules, no change requests, no tests. Steps 2-6 add a
    # planner first (harness/steps/planner.py) and treat a stop as the agent's own "done".
    mode: str = "spec"
    # "files": a change request arrives as spec/changes/CR<k>.md. "chat": its text arrives only
    # as the user message (companion files still land in spec/changes/), like a requirement
    # typed into a chat. Step 1 only.
    tickets_in: str = "files"
    # Continue an earlier run instead of starting empty (vague task): copy that run's workspace
    # (an absolute path outside the repo), then overlay the repo folder seed_dir (e.g. a
    # PROGRESS.md). first_message replaces the opening user message when set.
    start_from: str = ""
    seed_dir: str = ""
    first_message: str = ""
    # Before the builder starts, a reviewer with a fresh context checks the workspace against
    # BRIEF.md and its findings are added to the first message (harness/steps/review.py).
    review_first: bool = False

    def __post_init__(self) -> None:
        if self.tickets_in not in ("files", "chat"):
            raise ValueError(f"task.tickets_in must be files or chat, got {self.tickets_in!r}")
        if (self.start_from or self.review_first) and self.mode != "vague":
            raise ValueError("task.start_from and task.review_first are for the vague task only")
        if self.mode not in TASK_MODES:
            raise ValueError(f"task.mode must be one of {TASK_MODES}, got {self.mode!r}")
        if self.mode == "vague" and self.visible_tests:
            raise ValueError("task.mode vague has no visible tests: set task.visible_tests false")


@dataclass(frozen=True)
class Prices:
    """USD per million tokens. Only used when OpenRouter does not return a cost."""

    input: float
    output: float
    cache_read: float


@dataclass(frozen=True)
class RunConfig:
    step: str
    model: ModelConfig
    caps: Caps = field(default_factory=Caps)
    context: ContextConfig = field(default_factory=ContextConfig)
    shell: ShellConfig = field(default_factory=ShellConfig)
    verifier: VerifierConfig = field(default_factory=VerifierConfig)
    planner: PlannerConfig = field(default_factory=PlannerConfig)
    task: TaskConfig = field(default_factory=TaskConfig)
    prices: Prices | None = None  # optional override; otherwise fetched from OpenRouter
    workspace_root: str = "~/harness-runs"  # outside the repo; logs stay in runs/<name>/


def _section(raw: dict[str, Any], key: str) -> dict[str, Any]:
    value = raw.get(key, {})
    if not isinstance(value, dict):
        raise ValueError(f"config section '{key}' must be a mapping")
    return value


def parse_config(raw: dict[str, Any]) -> RunConfig:
    known = {
        "step",
        "model",
        "caps",
        "context",
        "shell",
        "verifier",
        "planner",
        "task",
        "prices",
        "workspace_root",
    }
    unknown = set(raw) - known
    if unknown:
        raise ValueError(f"unknown config keys: {sorted(unknown)}")
    model = _section(raw, "model")
    if "id" not in model or "provider_order" not in model:
        raise ValueError("model.id and model.provider_order are required")
    prices = raw.get("prices")
    return RunConfig(
        step=str(raw.get("step", "step1_naive")),
        model=ModelConfig(**model),
        caps=Caps(**_section(raw, "caps")),
        context=ContextConfig(**_section(raw, "context")),
        shell=ShellConfig(**_section(raw, "shell")),
        verifier=VerifierConfig(**_section(raw, "verifier")),
        planner=PlannerConfig(**_section(raw, "planner")),
        task=TaskConfig(**_section(raw, "task")),
        prices=Prices(**prices) if isinstance(prices, dict) else None,
        workspace_root=str(raw.get("workspace_root", "~/harness-runs")),
    )


def load_config(path: Path) -> RunConfig:
    raw = yaml.safe_load(path.read_text())
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: config must be a mapping")
    return parse_config(raw)
