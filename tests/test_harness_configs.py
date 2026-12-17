"""The spec-task run configs in harness/configs/spec/: both models, steps 1-6, smoke and full,
full-window."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from harness.cli import STEPS, main
from harness.core.config import Prices, load_config
from harness.core.model import request_body, uses_explicit_caching
from harness.core.pricing import worst_case_call_cost

CONFIGS = Path(__file__).parents[1] / "harness" / "configs"
SPEC = CONFIGS / "spec"
MODELS = {
    "haiku-5.5": ("anthropic/claude-haiku-5.5", ["anthropic"]),
    "qwen4-35b-a3b": ("qwen/qwen4-35b-a3b", ["alibaba"]),
}
# USD per million tokens of the pinned endpoints (harness/MODELS.md, fetched Dec 6, 2026).
LIST_PRICES = {"haiku-5.5": Prices(0.10, 0.50, 0.01), "qwen4-35b-a3b": Prices(0.06, 0.36, 0.003)}
FULL = (3.0, 400, 120.0)
SMOKE = (0.10, 30, 15.0)


def _name(step: int, model: str, smoke: bool) -> str:
    if smoke:
        return f"smoke/smoke-{model}.yaml" if step == 1 else f"smoke/smoke-step{step}-{model}.yaml"
    return f"step{step}-{model}.yaml"


def test_every_config_loads_and_names_a_step() -> None:
    files = sorted(CONFIGS.rglob("*.yaml"))
    assert len(files) >= 40
    for path in files:
        assert load_config(path).step in STEPS, path.name


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("step", [1, 2, 3, 4, 5, 6])
def test_both_models_have_a_full_and_a_smoke_config_per_step(model: str, step: int) -> None:
    model_id, provider = MODELS[model]
    for smoke, caps in ((False, FULL), (True, SMOKE)):
        config = load_config(SPEC / _name(step, model, smoke))
        assert config.step.startswith(f"step{step}_")
        assert (config.model.id, config.model.provider_order) == (model_id, provider)
        assert config.model.allow_fallbacks is False and config.model.temperature == 0
        assert config.model.max_tokens == 32768  # the same for both models
        got = (config.caps.max_spend_usd, config.caps.max_turns, config.caps.max_wall_minutes)
        assert got == caps
        assert config.context.max_tokens == 64000


@pytest.mark.parametrize("model", MODELS)
def test_full_window_configs_fit_the_window_and_the_spend_cap(model: str) -> None:
    for prefix, caps in (("", FULL), ("smoke/smoke-", SMOKE)):
        config = load_config(SPEC / f"{prefix}step1-fullwindow-{model}.yaml")
        assert config.step == "step1_naive"
        got = (config.caps.max_spend_usd, config.caps.max_turns, config.caps.max_wall_minutes)
        assert got == caps
        window = config.context.max_tokens
        if model == "haiku-5.5":
            assert 90_000 <= window < 100_000  # Haiku's prices rise 5x above 100K prompt tokens
        else:
            assert window + config.model.max_tokens < 1_000_000  # Alibaba's context length
        # The spend check before a call assumes a full window, no cache hits and a full reply.
        # Even then one call fits under the cap, so a run can always make calls.
        worst = worst_case_call_cost(LIST_PRICES[model], window, config.model.max_tokens)
        assert worst < config.caps.max_spend_usd
    assert worst < 0.08


def test_cache_breakpoints_follow_the_model_unless_the_config_says_so() -> None:
    haiku = load_config(SPEC / "step1-haiku-5.5.yaml").model
    qwen = load_config(SPEC / "step1-qwen4-35b-a3b.yaml").model
    qwen_window = load_config(SPEC / "step1-fullwindow-qwen4-35b-a3b.yaml").model
    assert uses_explicit_caching(haiku) and not uses_explicit_caching(qwen)
    assert uses_explicit_caching(qwen_window)
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    plain = request_body(qwen, messages, [])
    marked = request_body(qwen_window, messages, [])
    assert plain["messages"] == messages
    assert marked["messages"][1]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert marked["extra_body"]["provider"] == {"order": ["alibaba"], "allow_fallbacks": False}


def test_retired_configs_are_kept_and_marked() -> None:
    qwen3 = sorted(CONFIGS.rglob("*qwen3-coder-next.yaml"))
    assert len(qwen3) == 10
    assert all(path.parent == CONFIGS / "retired" for path in qwen3)
    retired = sorted((CONFIGS / "retired").glob("*.yaml"))
    assert len(retired) == 12  # Qwen3 Coder Next, plus the GLM and DeepSeek candidates
    assert all(path.read_text().startswith("# RETIRED") for path in retired)


@pytest.mark.skipif(sys.platform != "darwin", reason="the configs use the macOS sandbox")
@pytest.mark.parametrize(
    "config", ["smoke/smoke-qwen4-35b-a3b.yaml", "smoke/smoke-step1-fullwindow-qwen4-35b-a3b.yaml"]
)
def test_dry_run_of_the_new_step1_configs_completes(tmp_path: Path, config: str) -> None:
    argv = ["run", "--config", str(SPEC / config), "--name", "dry", "--dry-run"]
    argv += ["--runs-dir", str(tmp_path / "logs"), "--workspace-root", str(tmp_path / "ws")]
    assert main(argv) == 0
    summary = json.loads((tmp_path / "logs" / "dry" / "summary.json").read_text())
    # The dry-run script stops after three turns; the stage 1 tests fail, so the run ends.
    assert (summary["stop_reason"], summary["turns"]) == ("no_tool_calls", 3)
    assert (summary["change_requests"], summary["stage_released"]) == (5, 1)


@pytest.mark.skipif(sys.platform != "darwin", reason="the configs use the macOS sandbox")
def test_dry_run_without_visible_tests_releases_every_stage_unverified(tmp_path: Path) -> None:
    config = "smoke/smoke-step1-notests-haiku-5.5.yaml"
    assert load_config(SPEC / config).task.visible_tests is False
    assert load_config(SPEC / "step1-notests-haiku-5.5.yaml").task.visible_tests is False
    argv = ["run", "--config", str(SPEC / config), "--name", "dry", "--dry-run"]
    argv += ["--runs-dir", str(tmp_path / "logs"), "--workspace-root", str(tmp_path / "ws")]
    assert main(argv) == 0
    summary = json.loads((tmp_path / "logs" / "dry" / "summary.json").read_text())
    # Three script turns, then each stop releases the next change request without tests.
    assert (summary["stop_reason"], summary["turns"]) == ("done_unverified", 8)
    assert (summary["visible_tests"], summary["stage_released"], summary["stage_passed"]) == (
        False,
        6,
        0,
    )
    assert not (tmp_path / "ws" / "dry" / "workspace" / "visible_tests").exists()
