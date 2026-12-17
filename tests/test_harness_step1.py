"""Step 1 end to end with the scripted fake model: stop reasons, caps, truncation, logs, commits."""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from harness.cli import main, prepare_run
from harness.core import sandbox
from harness.core.caps import Budget
from harness.core.config import Prices, RunConfig, parse_config
from harness.core.context import Message
from harness.core.model import ScriptedModel, Usage, tool_call
from harness.core.tracing import NoTracer, langfuse_settings
from harness.core.workspace import git
from harness.steps.step1_naive import run_step

ZERO = Prices(0.0, 0.0, 0.0)


def _config(**overrides: Any) -> RunConfig:
    raw: dict[str, Any] = {
        "model": {"id": "fake/scripted", "provider_order": ["none"]},
        "shell": {"python_venv": False, "sandbox": sandbox.available()},
    }
    raw.update(overrides)
    return parse_config(raw)


def _forever(turn: int) -> Message:
    """A model that never stops: writes a new file every turn."""
    call = tool_call(f"c{turn}", "write_file", path=f"f{turn}.txt", content="x" * 400)
    return {"role": "assistant", "content": f"turn {turn}", "tool_calls": [call]}


def _rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def _run(tmp_path: Path, config: RunConfig, model: ScriptedModel, **kw: Any) -> dict[str, Any]:
    prices = kw.pop("prices", ZERO)
    run = prepare_run(config, "t", model, prices, tmp_path, workspace_root=tmp_path / "ws", **kw)
    return run_step(run)


@pytest.mark.skipif(sys.platform != "darwin", reason="dry-run config uses the macOS sandbox")
def test_dry_run_cli_end_to_end(tmp_path: Path) -> None:
    cfg = Path(__file__).parents[1] / "harness" / "configs" / "dry-run.yaml"
    argv = ["run", "--config", str(cfg), "--name", "dry", "--dry-run"]
    argv += ["--runs-dir", str(tmp_path / "logs"), "--workspace-root", str(tmp_path / "ws")]
    assert main(argv) == 0
    run_dir = tmp_path / "logs" / "dry"
    summary = json.loads((run_dir / "summary.json").read_text())
    assert summary["stop_reason"] == "no_tool_calls"
    assert summary["turns"] == 3
    workspace = Path(summary["workspace"])
    assert workspace == (tmp_path / "ws" / "dry" / "workspace").resolve()
    assert (workspace / "hello.py").read_text() == "print('hello')\n"
    assert "(deny network*)" in (run_dir / "sandbox.sb").read_text()
    tools = _rows(run_dir / "tools.jsonl")
    assert any(r["tool"] == "run_shell" and "hello" in r["output"] for r in tools)
    assert len(_rows(run_dir / "calls.jsonl")) == 3
    log = git(workspace, "log", "--format=%s")
    assert log.splitlines() == ["turn 1", "base: spec and visible_tests"]


def test_turn_cap(tmp_path: Path) -> None:
    summary = _run(tmp_path, _config(caps={"max_turns": 4}), ScriptedModel(_forever))
    assert summary["stop_reason"] == "cap_turns"
    assert summary["turns"] == 4
    assert len(summary["commits"]) == 4  # one commit per write batch


def test_spend_cap_from_reported_cost(tmp_path: Path) -> None:
    model = ScriptedModel(_forever, usage=Usage(1000, 100, 0, cost_usd=0.4))
    summary = _run(tmp_path, _config(caps={"max_spend_usd": 1.0}), model)
    assert summary["stop_reason"] == "cap_spend"
    assert summary["turns"] == 3  # 0.4 + 0.4 + 0.4 > 1.0, checked before the 4th call


def test_spend_cap_uses_price_list_and_never_overshoots(tmp_path: Path) -> None:
    # No cost from the API: 1000 prompt + 100 completion at $100/$500 per M = $0.15 per call.
    model = ScriptedModel(_forever, usage=Usage(1000, 100, 0, cost_usd=None))
    prices = Prices(input=100.0, output=500.0, cache_read=10.0)
    # max_tokens above the 100 completion tokens, so no reply counts as cut off.
    model_cfg = {"id": "fake/scripted", "provider_order": ["none"], "max_tokens": 200}
    config = _config(caps={"max_spend_usd": 1.0}, model=model_cfg)
    summary = _run(tmp_path, config, model, prices=prices)
    assert summary["stop_reason"] == "cap_spend"
    assert summary["cost_usd"] <= 1.0
    calls = _rows(tmp_path / "t" / "calls.jsonl")
    assert calls[0]["cost_source"] == "price_list"
    assert calls[0]["cost_usd"] == 0.15


def test_wall_clock_cap(tmp_path: Path) -> None:
    now = [0.0]

    def tick() -> None:
        now[0] += 60.0  # each call takes one minute

    config = _config(caps={"max_wall_minutes": 2.5})
    budget = Budget(config.caps, clock=lambda: now[0])
    summary = _run(tmp_path, config, ScriptedModel(_forever, on_call=tick), budget=budget)
    assert summary["stop_reason"] == "cap_wall_clock"
    assert summary["turns"] == 3


def test_truncation_drops_oldest_and_run_goes_on(tmp_path: Path) -> None:
    model = ScriptedModel(_forever)
    config = _config(caps={"max_turns": 12}, context={"max_tokens": 1500})
    summary = _run(tmp_path, config, model)
    assert summary["stop_reason"] == "cap_turns"
    calls = _rows(tmp_path / "t" / "calls.jsonl")
    assert any(c["truncated"] for c in calls)
    assert all(c["context_tokens_scaled"] <= 1500 for c in calls)
    last_prompt = model.seen[-1]
    assert last_prompt[0]["role"] == "system" and last_prompt[1]["role"] == "user"
    assert last_prompt[2]["role"] == "assistant"


def test_truncation_uses_the_real_prompt_tokens_of_the_last_call(tmp_path: Path) -> None:
    # The provider counts twice the chars/4 estimate: the cap must hold in its tokens.
    model = ScriptedModel(_forever)
    real = model.complete

    def doubled(messages: list[Message], tools: list[dict[str, Any]], choice: Any = None) -> Any:
        reply = real(messages, tools, choice)
        u = reply.usage
        return replace(reply, usage=replace(u, prompt_tokens=2 * u.prompt_tokens))

    model.complete = doubled  # type: ignore[method-assign]
    config = _config(caps={"max_turns": 12}, context={"max_tokens": 1500})
    _run(tmp_path, config, model)
    calls = _rows(tmp_path / "t" / "calls.jsonl")
    assert calls[0]["token_ratio_used"] == 1.0
    assert all(c["token_ratio_next"] == 2.0 for c in calls)
    later = calls[1:]
    assert all(c["context_tokens_scaled"] <= 1500 for c in later)
    assert all(c["prompt_tokens"] <= 1500 for c in later)  # the real count stays under the cap
    assert max(c["context_tokens_est"] for c in later) <= 750


def test_model_error_stops_cleanly(tmp_path: Path) -> None:
    def broken(turn: int) -> Message:
        raise ConnectionError("provider down")

    summary = _run(tmp_path, _config(), ScriptedModel(broken))
    assert summary["stop_reason"].startswith("model_error: ConnectionError")
    assert (tmp_path / "t" / "summary.json").exists()


def test_cut_off_reply_is_not_executed_and_the_run_goes_on(tmp_path: Path) -> None:
    # Turn 1 hits the output limit holding a cut-off write; turn 2 writes; turn 3 stops.
    def script(turn: int) -> Message:
        if turn == 0:
            partial = tool_call("c0", "write_file", path="big.py")
            partial["function"]["arguments"] = '{"path": "big.py", "content": "x = 1'
            return {"role": "assistant", "content": "", "tool_calls": [partial]}
        if turn == 1:
            call = tool_call("c1", "write_file", path="small.py", content="x = 1\n")
            return {"role": "assistant", "content": "smaller", "tool_calls": [call]}
        return {"role": "assistant", "content": "Done."}

    model = ScriptedModel(script, finish=lambda t: "length" if t == 0 else "stop")
    config = _config(model={"id": "fake/scripted", "provider_order": ["none"], "max_tokens": 50})
    summary = _run(tmp_path, config, model)
    assert summary["stop_reason"] == "no_tool_calls"
    assert summary["turns"] == 3
    assert summary["cut_off_replies"] == 1
    assert summary["last_finish_reason"] == "stop"
    assert summary["final_text"] == "Done."
    workspace = Path(summary["workspace"])
    assert not (workspace / "big.py").exists() and (workspace / "small.py").exists()
    second_prompt = model.seen[1]
    assert not any(m.get("tool_calls") for m in second_prompt)  # partial call never sent back
    assert second_prompt[-1] == {
        "role": "user",
        "content": "Your last reply was cut off at the output limit of 50 tokens,"
        " so nothing was executed. Write smaller pieces.",
    }
    calls = _rows(tmp_path / "t" / "calls.jsonl")
    assert [c["cut_off"] for c in calls] == [True, False, False]
    assert not any(
        r["tool"] == "write_file" and "big.py" in r["args"]
        for r in _rows(tmp_path / "t" / "tools.jsonl")
    )


def test_cut_off_counted_by_tokens_when_the_provider_says_tool_calls(tmp_path: Path) -> None:
    # Parasail reports finish_reason "tool_calls" for a reply that hit max_tokens.
    def script(turn: int) -> Message:
        if turn == 0:
            partial = tool_call("c0", "write_file", path="big.py")
            partial["function"]["arguments"] = '{"path": "big.py", "content": "x'
            return {"role": "assistant", "content": "", "tool_calls": [partial]}
        return {"role": "assistant", "content": "Done."}

    def usage(turn: int) -> Usage:
        return Usage(prompt_tokens=100, completion_tokens=50 if turn == 0 else 5, cost_usd=0.0)

    model = ScriptedModel(script, usage=usage, finish=lambda t: "tool_calls" if t == 0 else "stop")
    config = _config(model={"id": "fake/scripted", "provider_order": ["none"], "max_tokens": 50})
    summary = _run(tmp_path, config, model)
    assert summary["cut_off_replies"] == 1
    assert summary["tool_arg_errors"] == 0
    assert "cut off at the output limit of 50 tokens" in model.seen[1][-1]["content"]


def test_tool_argument_errors_are_plain_and_counted(tmp_path: Path) -> None:
    def script(turn: int) -> Message:
        if turn == 0:
            empty = tool_call("c0", "run_shell")
            broken = tool_call("c1", "write_file")
            broken["function"]["arguments"] = '{"path": "a.py", "content": "unterminated'
            return {"role": "assistant", "content": "", "tool_calls": [empty, broken]}
        return {"role": "assistant", "content": "Done."}

    model = ScriptedModel(script)
    summary = _run(tmp_path, _config(), model)
    assert summary["tool_arg_errors"] == 2
    results = [m["content"] for m in model.seen[1] if m["role"] == "tool"]
    assert results[0] == "run_shell needs a string argument `command`. Nothing was executed."
    assert results[1].startswith("The tool arguments were not valid JSON: Unterminated string")
    assert results[1].endswith("Nothing was executed.")
    assert not any("Error" in r for r in results)
    tools = [r for r in _rows(tmp_path / "t" / "tools.jsonl") if not r["tool"].startswith("_")]
    assert [r["arg_error"] for r in tools] == [True, True]


def test_workspace_inside_the_repo_is_refused(tmp_path: Path) -> None:
    repo = Path(__file__).parents[1]
    with pytest.raises(ValueError, match="outside the repo"):
        prepare_run(_config(), "t", ScriptedModel(_forever), ZERO, tmp_path, workspace_root=repo)


class RecordingTracer(NoTracer):
    """Stands in for LangfuseTracer: records what it was given, in order."""

    def __init__(self) -> None:
        self.events: list[tuple[Any, ...]] = []
        self.trace_id = "test-trace"

    def start_model(self, turn: int, messages: list[Message]) -> Any:
        self.events.append(("model", turn, len(messages)))
        return turn

    def end_model(self, handle: Any, reply: Any, cost_usd: float, error: str = "") -> None:
        self.events.append(("model_end", handle, reply is not None))

    def start_tool(self, turn: int, name: str, arguments: str) -> Any:
        self.events.append(("tool", turn, name))
        return name

    def end_tool(self, handle: Any, output: str, ok: bool) -> None:
        self.events.append(("tool_end", handle, ok))


def test_tracing_changes_nothing_the_agent_sees(tmp_path: Path) -> None:
    config = _config(caps={"max_turns": 4})
    plain, traced = ScriptedModel(_forever), ScriptedModel(_forever)
    _run(tmp_path / "a", config, plain)
    tracer = RecordingTracer()
    summary = _run(tmp_path / "b", config, traced, tracer=tracer)
    assert traced.seen == plain.seen
    assert summary["langfuse_trace_id"] == "test-trace"
    assert tracer.events[:4] == [
        ("model", 1, 2),
        ("model_end", 1, True),
        ("tool", 1, "write_file"),
        ("tool_end", "write_file", True),
    ]
    assert sum(1 for e in tracer.events if e[0] == "model") == 4


def test_langfuse_settings_name_the_missing_variable_never_a_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
        "LANGFUSE_HOST",
        "LANGFUSE_BASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    env = tmp_path / ".env"
    env.write_text("LANGFUSE_PUBLIC_KEY=pk-not-real\nLANGFUSE_HOST='https://h.example'\n")
    with pytest.raises(RuntimeError) as err:
        langfuse_settings(env)
    assert "LANGFUSE_SECRET_KEY" in str(err.value)
    assert "pk-not-real" not in str(err.value) and "LANGFUSE_PUBLIC_KEY" not in str(err.value)
    env.write_text(env.read_text() + "LANGFUSE_SECRET_KEY=sk-not-real\n")
    assert langfuse_settings(env)["base_url"] == "https://h.example"
    env.write_text(env.read_text() + "LANGFUSE_BASE_URL=https://b.example\n")
    assert langfuse_settings(env)["base_url"] == "https://b.example"
