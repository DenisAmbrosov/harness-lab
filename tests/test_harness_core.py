"""Harness pieces without a graph: config, truncation, pricing, caps, tools, workspace isolation."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from harness.cli import REPO_ROOT, STEPS
from harness.core.caps import Budget
from harness.core.config import (
    Caps,
    ModelConfig,
    Prices,
    ShellConfig,
    load_config,
    parse_config,
)
from harness.core.context import Message, calibrated_ratio, drop_oldest, estimate_tokens
from harness.core.model import forced_tool, request_body, tool_call
from harness.core.pricing import cost_from_tokens, prices_from_endpoints, worst_case_call_cost
from harness.core.tools import Tools
from harness.core.workspace import FORBIDDEN, assert_isolated, create_workspace

CONFIGS = sorted((REPO_ROOT / "harness" / "configs").rglob("*.yaml"))

# --- config -------------------------------------------------------------------------------


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.name)
def test_every_shipped_config_loads(path: Path) -> None:
    config = load_config(path)
    assert config.step in STEPS
    assert config.model.allow_fallbacks is False
    assert config.model.provider_order


def test_config_defaults_match_step1() -> None:
    config = parse_config({"model": {"id": "x/y", "provider_order": ["p"]}})
    assert config.caps.max_spend_usd == 3.00
    assert config.context.max_tokens == 64_000
    assert config.context.chars_per_token == 4
    assert config.shell.timeout_s == 120
    assert config.shell.max_output_chars == 8_000
    assert config.model.temperature == 0


def test_config_rejects_unknown_keys_and_missing_model() -> None:
    with pytest.raises(ValueError, match="unknown"):
        parse_config({"model": {"id": "x", "provider_order": ["p"]}, "judge": {}})
    with pytest.raises(ValueError, match="required"):
        parse_config({"model": {"id": "x"}})


# --- truncation -----------------------------------------------------------------------------


def _history(units: int, size: int = 400) -> list[Message]:
    msgs: list[Message] = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "start"},
    ]
    for i in range(units):
        call = {"id": f"c{i}", "type": "function", "function": {"name": "f", "arguments": "{}"}}
        msgs.append({"role": "assistant", "content": f"a{i}", "tool_calls": [call]})
        msgs.append({"role": "tool", "tool_call_id": f"c{i}", "content": "x" * size})
    return msgs


def test_no_truncation_under_the_cap() -> None:
    msgs = _history(3)
    cut = drop_oldest(msgs, max_tokens=10_000, chars_per_token=4)
    assert cut.messages == msgs and cut.dropped == 0


def test_drop_oldest_keeps_head_and_newest_and_pairs() -> None:
    msgs = _history(10)
    cap = estimate_tokens(msgs, 4) // 2
    cut = drop_oldest(msgs, max_tokens=cap, chars_per_token=4)
    assert cut.tokens <= cap
    assert cut.messages[:2] == msgs[:2]
    assert cut.messages[-2:] == msgs[-2:]
    assert cut.dropped > 0 and cut.dropped % 2 == 0  # whole assistant+tool units only
    tail = cut.messages[2:]
    assert tail[0]["role"] == "assistant"  # never starts with an orphaned tool result
    ids = {c["id"] for m in tail for c in m.get("tool_calls", [])}
    assert all(m["tool_call_id"] in ids for m in tail if m["role"] == "tool")


def test_drop_oldest_never_drops_the_newest_unit_even_if_over() -> None:
    msgs = _history(3, size=100_000)
    cut = drop_oldest(msgs, max_tokens=10, chars_per_token=4)
    assert cut.messages == msgs[:2] + msgs[-2:]


def test_ratio_scales_the_estimate_so_the_cap_is_in_real_tokens() -> None:
    msgs = _history(10)
    est = estimate_tokens(msgs, 4)
    plain = drop_oldest(msgs, max_tokens=est, chars_per_token=4)
    assert plain.dropped == 0 and plain.tokens == plain.estimate == est
    doubled = drop_oldest(msgs, max_tokens=est, chars_per_token=4, ratio=2.0)
    assert doubled.dropped > 0
    assert doubled.tokens <= est and doubled.tokens == int(doubled.estimate * 2.0)


def test_calibrated_ratio_is_real_over_estimate_and_keeps_old_without_usage() -> None:
    assert calibrated_ratio(1600, 1000, 1.0) == 1.6
    assert calibrated_ratio(0, 1000, 1.3) == 1.3
    assert calibrated_ratio(500, 0, 1.3) == 1.3


# --- pricing and caps ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "prices"),
    [
        ("spec/smoke/smoke-haiku-5.5.yaml", Prices(input=0.10, output=0.50, cache_read=0.01)),
        ("retired/smoke-qwen3-coder-next.yaml", Prices(input=0.12, output=0.80, cache_read=0.07)),
    ],
)
def test_smoke_caps_leave_room_for_calls_at_full_max_tokens(name: str, prices: Prices) -> None:
    # Prices from harness/MODELS.md. A full-context call at full max_tokens must fit the cap
    # at least twice, so a smoke run is never stopped by its worst-case estimate alone.
    config = load_config(REPO_ROOT / "harness" / "configs" / name)
    worst = worst_case_call_cost(prices, config.context.max_tokens, config.model.max_tokens)
    assert config.model.max_tokens == 32_768
    assert 2 * worst < config.caps.max_spend_usd


def test_cost_from_tokens_uses_cache_price_for_cached_tokens() -> None:
    prices = Prices(input=1.0, output=5.0, cache_read=0.1)
    # 1M prompt of which 0.5M cached, 0.2M completion
    assert cost_from_tokens(prices, 1_000_000, 200_000, 500_000) == pytest.approx(0.5 + 0.05 + 1.0)


def test_prices_pick_pinned_provider_else_most_expensive() -> None:
    data = {
        "data": {
            "endpoints": [
                {"tag": "cheap/fp4", "pricing": {"prompt": "0.0000001", "completion": "0.0000002"}},
                {
                    "tag": "z-ai/fp8",
                    "pricing": {
                        "prompt": "0.00000015",
                        "completion": "0.0000005",
                        "input_cache_read": "0.00000003",
                    },
                },
            ]
        }
    }
    pinned = prices_from_endpoints(data, ["z-ai"])
    assert (pinned.input, pinned.output, pinned.cache_read) == pytest.approx((0.15, 0.5, 0.03))
    assert prices_from_endpoints(data, ["gone"]).input == pytest.approx(0.15)


def test_budget_stops_on_each_cap() -> None:
    now = [0.0]
    budget = Budget(Caps(max_spend_usd=1.0, max_turns=2, max_wall_minutes=1.0), lambda: now[0])
    assert budget.stop_reason() is None
    assert budget.stop_reason(next_call_worst_usd=1.5) == "cap_spend"
    budget.record_call(0.2)
    budget.record_call(0.2)
    assert budget.stop_reason() == "cap_turns"
    budget.turns = 0
    now[0] = 61.0
    assert budget.stop_reason() == "cap_wall_clock"


# --- tools ------------------------------------------------------------------------------------


def test_shell_env_has_no_secrets_or_repo_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test-not-real")
    monkeypatch.setenv("PYTHONPATH", str(REPO_ROOT / "reference"))
    tools = Tools(tmp_path, ShellConfig())
    out = tools.call("run_shell", '{"command": "env"}').output
    assert "OPENROUTER" not in out
    assert "PYTHONPATH" not in out
    assert "VIRTUAL_ENV" not in out
    assert str(REPO_ROOT / ".venv") not in out


def test_shell_timeout_and_truncation(tmp_path: Path) -> None:
    tools = Tools(tmp_path, ShellConfig(timeout_s=0.5, max_output_chars=100))
    slow = tools.call("run_shell", '{"command": "sleep 5"}')
    assert not slow.ok and "timeout" in slow.output
    loud = tools.call("run_shell", '{"command": "yes | head -c 5000"}')
    assert "[truncated" in loud.output and len(loud.output) < 200


def test_file_tools_stay_inside_workspace(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    (tmp_path / "secret.txt").write_text("hidden")
    tools = Tools(ws, ShellConfig())
    for name, args in [
        ("read_file", '{"path": "../secret.txt"}'),
        ("write_file", '{"path": "../x.txt", "content": "x"}'),
        ("list_dir", '{"path": ".."}'),
    ]:
        res = tools.call(name, args)
        assert not res.ok and "outside the workspace" in res.output
    assert tools.call("write_file", '{"path": "a/b.py", "content": "1"}').ok
    assert tools.call("read_file", '{"path": "a/b.py"}').output == "1"


def test_tool_argument_checks_are_the_same_for_every_tool(tmp_path: Path) -> None:
    tools = Tools(tmp_path, ShellConfig())
    cases = [
        ("read_file", "{}", "read_file needs a string argument `path`. Nothing was executed."),
        ("write_file", '{"path": "a"}', "write_file needs a string argument `content`."),
        ("run_shell", '{"command": ["ls"]}', "run_shell needs a string argument `command`."),
        ("list_dir", '{"path": 3}', "list_dir needs a string argument `path`."),
        ("run_shell", "[1]", "The tool arguments must be a JSON object. Nothing was executed."),
        ("read_file", "{bad", "The tool arguments were not valid JSON: "),
    ]
    for name, args, expected in cases:
        res = tools.call(name, args)
        assert not res.ok and res.arg_error and res.output.startswith(expected), res.output
    assert tools.call("list_dir", "{}").ok  # path is optional for list_dir
    assert not tools.call("nope", "{}").arg_error


def test_anthropic_requests_carry_cache_breakpoints_and_others_none() -> None:
    history: list[Message] = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "start"},
        {"role": "assistant", "content": "", "tool_calls": [tool_call("c0", "list_dir")]},
        {"role": "tool", "tool_call_id": "c0", "content": "spec/"},
    ]
    before = json.dumps(history)
    haiku = ModelConfig(id="anthropic/claude-haiku-5.5", provider_order=["anthropic"])
    body = request_body(haiku, history, [])
    sent = body["messages"]
    marked = [i for i, m in enumerate(sent) if "cache_control" in json.dumps(m)]
    assert marked == [0, 3]
    assert sent[0]["content"] == [
        {"type": "text", "text": "sys", "cache_control": {"type": "ephemeral"}}
    ]
    assert sent[3]["content"][0]["text"] == "spec/"  # same text the model saw before
    assert sent[1:3] == history[1:3]
    assert json.dumps(history) == before  # the run's own history is not modified
    qwen = ModelConfig(id="qwen/qwen3-coder-next", provider_order=["parasail"])
    assert request_body(qwen, history, [])["messages"] == history
    assert "cache_control" not in json.dumps(request_body(qwen, history, []))


def test_tool_choice_is_sent_only_when_set() -> None:
    model = ModelConfig(id="qwen/qwen3-coder-next", provider_order=["parasail"])
    history: list[Message] = [{"role": "user", "content": "hi"}]
    assert "tool_choice" not in request_body(model, history, [])
    assert request_body(model, history, [], "none")["tool_choice"] == "none"
    forced = forced_tool("submit_verdict")
    assert forced == {"type": "function", "function": {"name": "submit_verdict"}}
    assert request_body(model, history, [], forced)["tool_choice"] == forced


# --- workspace isolation -----------------------------------------------------------------------


def _fake_repo(root: Path) -> Path:
    for rel in [
        "spec/CITY.md",
        "spec/reviews/SUMMARY.md",
        "spec/examples/tiny/map.json",
        "spec/hidden_tests/sneaky.py",  # a forbidden name nested inside an allowed source
        "visible_tests/test_visible.py",
        "hidden_tests/test_hidden.py",
        "reference/city/engine.py",
        "crosscheck/engine_b/city.py",
        "experiment/notes.md",
        ".env",
    ]:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(rel)
    return root


def _all_files(root: Path) -> set[str]:
    return {
        str(p.relative_to(root))
        for p in root.rglob("*")
        if p.is_file() and ".git" not in p.relative_to(root).parts
    }


def test_workspace_copies_only_spec_and_visible_tests(tmp_path: Path) -> None:
    repo = _fake_repo(tmp_path / "repo")
    ws = tmp_path / "ws"
    create_workspace(repo, ws)
    assert _all_files(ws) == {
        ".gitignore",
        "pytest.ini",
        "spec/CITY.md",
        "spec/examples/tiny/map.json",
        "visible_tests/test_visible.py",
    }


def test_real_repo_workspace_has_no_hidden_material(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    create_workspace(REPO_ROOT, ws)
    for rel in _all_files(ws):
        parts = set(Path(rel).parts)
        assert not parts & FORBIDDEN, rel
        assert not rel.startswith("spec/reviews"), rel
    hidden_names = {p.name for p in (REPO_ROOT / "hidden_tests").rglob("*.py")}
    visible_names = {p.name for p in (REPO_ROOT / "visible_tests").rglob("*.py")}
    ws_names = {Path(rel).name for rel in _all_files(ws)}
    assert not (ws_names & hidden_names) - visible_names


def test_assert_isolated_catches_a_leak(tmp_path: Path) -> None:
    (tmp_path / "visible_tests" / "hidden_tests").mkdir(parents=True)
    with pytest.raises(AssertionError, match="forbidden"):
        assert_isolated(tmp_path)
    (tmp_path / "visible_tests" / "hidden_tests").rmdir()
    (tmp_path / "notes.md").write_text("x")
    with pytest.raises(AssertionError, match="unexpected"):
        assert_isolated(tmp_path, fresh=True)


def test_pytest_in_workspace_does_not_see_repo_config() -> None:
    """The repo's pyproject puts reference/ on pythonpath; the workspace pytest.ini must win."""
    ws = REPO_ROOT / "runs" / "_pytest_rootdir_check"
    shutil.rmtree(ws, ignore_errors=True)
    try:
        create_workspace(REPO_ROOT, ws)
        out = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-p", "no:cacheprovider"],
            cwd=ws,
            capture_output=True,
            text=True,
        )
        assert f"rootdir: {ws}" in out.stdout, out.stdout
        assert "configfile: pytest.ini" in out.stdout, out.stdout
    finally:
        shutil.rmtree(ws, ignore_errors=True)


def test_tool_output_shows_workspace_relative_paths(tmp_path: Path) -> None:
    # Tool output must not show the host path (it holds the username).
    ws = tmp_path / "run" / "workspace"
    ws.mkdir(parents=True)
    tools = Tools(ws, ShellConfig())
    host = str(ws.resolve())
    missing = tools.call("read_file", '{"path": "city/nope.py"}')
    assert not missing.ok and "city/nope.py" in missing.output
    assert host not in missing.output and str(tmp_path) not in missing.output
    assert tools.call("run_shell", '{"command": "pwd"}').output.startswith(".\n")
    tools.call("write_file", json.dumps({"path": "boom.py", "content": "raise ValueError(1)\n"}))
    crash = tools.call("run_shell", '{"command": "python3 \\"$PWD/boom.py\\""}').output
    assert 'File "boom.py", line 1' in crash and host not in crash
    sibling = tools.call("run_shell", '{"command": "echo $HOME/../venv"}').output
    assert sibling.startswith("../venv\n")
    tools.call("write_file", json.dumps({"path": "note.txt", "content": f"at {host}/x\n"}))
    assert tools.call("read_file", '{"path": "note.txt"}').output == f"at {host}/x\n"


def test_file_tools_refuse_the_workspace_git(tmp_path: Path) -> None:
    """.git belongs to the harness: a hook or config written there would run on the host."""
    from harness.core.config import ShellConfig

    (tmp_path / ".git").mkdir()
    tools = Tools(tmp_path, ShellConfig())
    for path in (".git/config", ".git/hooks/pre-commit", "a/../.git/config"):
        res = tools.call("write_file", json.dumps({"path": path, "content": "x"}))
        assert not res.ok, path
    assert not (tmp_path / ".git" / "config").exists()


def test_harness_git_runs_no_hook_or_fsmonitor_from_the_workspace(tmp_path: Path) -> None:
    """The attack: the agent plants a pre-commit hook and an fsmonitor command in .git, then the
    harness commits on the host. Neither may run."""
    from harness.core.workspace import commit_if_changed, git

    ws = tmp_path / "ws"
    ws.mkdir()
    git(ws, "init", "-q", "-b", "main")
    (ws / "a.txt").write_text("1\n")
    commit_if_changed(ws, "base")
    marker_hook, marker_fsm = tmp_path / "hook-ran", tmp_path / "fsmonitor-ran"
    hook = ws / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\ntouch {marker_hook}\n")
    hook.chmod(0o755)
    with (ws / ".git" / "config").open("a") as f:
        f.write(f'[core]\n\tfsmonitor = "touch {marker_fsm}; true"\n')
    (ws / "a.txt").write_text("2\n")
    assert commit_if_changed(ws, "turn 1") is not None
    assert not marker_hook.exists()
    assert not marker_fsm.exists()


@pytest.mark.parametrize("module", ["score", "score_acceptance", "score_generic"])
def test_scorers_hide_credentials_from_the_agent_code(module: str) -> None:
    import importlib

    sys.path.insert(0, str(REPO_ROOT / "tools"))
    try:
        private = importlib.import_module(module)._private
    finally:
        sys.path.remove(str(REPO_ROOT / "tools"))
    for name in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "LANGFUSE_HOST", "GH_TOKEN"):
        assert private(name), name
    for name in ("PATH", "HOME", "LANG"):
        assert not private(name), name
