"""The vague-task configs: both models, steps 1-6, full and smoke, and a dry run of each."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from harness.cli import main
from harness.core.config import load_config

CONFIGS = Path(__file__).parents[1] / "harness" / "configs" / "vague"


MODELS = {"haiku-5.5": "anthropic/claude-haiku-5.5", "qwen4-35b-a3b": "qwen/qwen4-35b-a3b"}


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("step", [1, 2, 3, 4, 5, 6])
def test_vague_configs_exist_for_both_models_full_and_smoke(model: str, step: int) -> None:
    for prefix, caps in (("", (3.0, 400, 120.0)), ("smoke/smoke-", (0.10, 30, 15.0))):
        config = load_config(CONFIGS / f"{prefix}step{step}-vague-{model}.yaml")
        assert config.step.startswith(f"step{step}_")
        assert (config.task.mode, config.task.visible_tests) == ("vague", False)
        assert config.model.id == MODELS[model]
        got = (config.caps.max_spend_usd, config.caps.max_turns, config.caps.max_wall_minutes)
        assert got == caps


@pytest.mark.skipif(sys.platform != "darwin", reason="the configs use the macOS sandbox")
@pytest.mark.parametrize("step", [2, 3, 4, 5, 6])
def test_dry_run_of_each_vague_step_completes(tmp_path: Path, step: int) -> None:
    cfg = CONFIGS / "smoke" / f"smoke-step{step}-vague-qwen4-35b-a3b.yaml"
    argv = ["run", "--config", str(cfg), "--name", "dry", "--dry-run"]
    argv += ["--runs-dir", str(tmp_path / "logs"), "--workspace-root", str(tmp_path / "ws")]
    assert main(argv) == 0
    summary = json.loads((tmp_path / "logs" / "dry" / "summary.json").read_text())
    assert summary["task_mode"] == "vague" and summary["step"].startswith(f"step{step}_")
    # The dry-run planner writes no SPEC.md; the builder stops at once.
    assert summary["spec_written"] is False
    want = "done_unverified" if step < 5 else "cap_turns"  # the verifier never approves
    assert summary["stop_reason"] == want
    ws = tmp_path / "ws" / "dry" / "workspace"
    assert not (ws / "hello.py").exists()  # the planner's file was restored
