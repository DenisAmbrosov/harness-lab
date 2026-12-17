"""Steps 2-5 end to end with the scripted fake model, on a tiny fake repo whose one visible test
passes once the agent writes `solved.py`. The shell runs unsandboxed with this repo's venv."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from harness.cli import main, prepare_run
from harness.core.config import Prices, RunConfig, parse_config
from harness.core.context import Message
from harness.core.model import ScriptedModel, tool_call
from harness.core.run import Run
from harness.core.tools import Tools
from harness.core.tracing import LangfuseTracer, NoTracer
from harness.core.workspace import git
from harness.steps import (
    step2_keep_going,
    step3_state_on_disk,
    step4_context_reset,
    step5_verifier,
)

ZERO = Prices(0.0, 0.0, 0.0)
CONFIGS = Path(__file__).parents[1] / "harness" / "configs"

SPEC = """# Fake city

**R1. Load.** Read the map.

**R2. Ledger.** Money moves by transfer.

**R3. Roads only.** Citizens walk on roads.
"""
VISIBLE_TEST = """from pathlib import Path


def test_solved() -> None:
    assert Path("solved.py").exists()


def test_always() -> None:
    assert True
"""


def _fake_repo(root: Path) -> Path:
    (root / "spec").mkdir(parents=True)
    (root / "spec" / "CITY.md").write_text(SPEC)
    (root / "visible_tests").mkdir()
    (root / "visible_tests" / "test_fake.py").write_text(VISIBLE_TEST)
    (root / "hidden_tests").mkdir()
    (root / "hidden_tests" / "test_secret.py").write_text("SECRET = 1\n")
    return root


def _config(**overrides: Any) -> RunConfig:
    raw: dict[str, Any] = {
        "model": {"id": "fake/scripted", "provider_order": ["none"]},
        "shell": {"python_venv": False, "sandbox": False},
    }
    raw.update(overrides)
    return parse_config(raw)


def _prepare(tmp_path: Path, config: RunConfig, model: ScriptedModel, **kw: Any) -> Run:
    repo = _fake_repo(tmp_path / "repo")
    run = prepare_run(
        config,
        "t",
        model,
        ZERO,
        tmp_path / "logs",
        repo_root=repo,
        workspace_root=tmp_path / "ws",
        **kw,
    )
    # `python` with pytest on PATH, as the run's own venv would give it.
    run.tools = Tools(run.workspace, config.shell, venv_bin=Path(sys.executable).parent)
    return run


def _rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def _write(turn: int, path: str, content: str = "x = 1\n") -> Message:
    call = tool_call(f"c{turn}", "write_file", path=path, content=content)
    return {"role": "assistant", "content": f"turn {turn}", "tool_calls": [call]}


def _done(text: str = "Done.") -> Message:
    return {"role": "assistant", "content": text}


def _script(*replies: Callable[[int], Message]) -> Callable[[int], Message]:
    """Reply i comes from replies[i]; the last one repeats."""
    return lambda turn: replies[min(turn, len(replies) - 1)](turn)


# --- step 2: keep going ---------------------------------------------------------------------


def test_step2_stop_with_failing_tests_gets_the_counts_and_goes_on(tmp_path: Path) -> None:
    # Turn 1 stops too early; the harness says the tests fail; turn 2 writes; turn 3 stops.
    model = ScriptedModel(
        _script(lambda t: _done(), lambda t: _write(t, "solved.py"), lambda t: _done())
    )
    run = _prepare(tmp_path, _config(), model)
    summary = step2_keep_going.run_step(run)
    assert summary["stop_reason"] == "done_tests_pass"
    assert summary["turns"] == 3
    note = model.seen[1][-1]
    assert note["role"] == "user"
    assert note["content"].startswith(
        "You stopped, but the visible tests fail: 1 failed, 1 passed. Continue.\n\n"
    )
    assert "FAILED visible_tests/test_fake.py::test_solved" in note["content"]
    assert str(run.workspace) not in note["content"]
    checks = [
        r for r in _rows(tmp_path / "logs" / "t" / "tools.jsonl") if r["tool"] == "_visible_tests"
    ]
    assert [r["ok"] for r in checks] == [False, True]


def test_step2_caps_still_end_the_run(tmp_path: Path) -> None:
    model = ScriptedModel(lambda t: _done())  # never does anything, never passes
    summary = step2_keep_going.run_step(_prepare(tmp_path, _config(caps={"max_turns": 3}), model))
    assert summary["stop_reason"] == "cap_turns"
    assert summary["turns"] == 3


# --- step 3: state on disk ------------------------------------------------------------------


def test_step3_writes_the_state_files_from_the_spec_and_shows_them(tmp_path: Path) -> None:
    model = ScriptedModel(_script(lambda t: _write(t, "solved.py"), lambda t: _done()))
    run = _prepare(tmp_path, _config(), model)
    summary = step3_state_on_disk.run_step(run)
    assert summary["stop_reason"] == "done_tests_pass"
    features = json.loads((run.workspace / "features.json").read_text())
    assert features == [
        {"id": "R1", "title": "Load", "passes": False},
        {"id": "R2", "title": "Ledger", "passes": False},
        {"id": "R3", "title": "Roads only", "passes": False},
    ]
    assert not (run.workspace / "hidden_tests").exists()
    system, head = model.seen[0]
    assert "update PROGRESS.md" in system["content"]
    assert head["content"].startswith(step3_state_on_disk.step1.FIRST_MESSAGE)
    assert "Current PROGRESS.md:\n```\n# Progress" in head["content"]
    assert '"id": "R3"' in head["content"]


def test_step3_head_is_re_rendered_only_when_messages_are_dropped(tmp_path: Path) -> None:
    # Every turn rewrites PROGRESS.md with the turn number. The head keeps its first render
    # until the first drop, then shows the file as it is at that call.
    def script(turn: int) -> Message:
        call = tool_call(f"c{turn}", "write_file", path="PROGRESS.md", content=f"at turn {turn}")
        return {"role": "assistant", "content": "x" * 300, "tool_calls": [call]}

    model = ScriptedModel(script)
    config = _config(caps={"max_turns": 12}, context={"max_tokens": 1500})
    summary = step3_state_on_disk.run_step(_prepare(tmp_path, config, model))
    assert summary["stop_reason"] == "cap_turns"
    calls = _rows(tmp_path / "logs" / "t" / "calls.jsonl")
    first_drop = next(i for i, c in enumerate(calls) if c["truncated"])
    assert first_drop > 1
    for i, seen in enumerate(model.seen):
        head = seen[1]["content"]
        if i < first_drop:
            assert "Nothing yet." in head  # the render from the first call, unchanged
        else:
            assert "Nothing yet." not in head
    assert f"at turn {first_drop - 1}" in model.seen[first_drop][1]["content"]
    assert f"at turn {len(calls) - 2}" in model.seen[-1][1]["content"]


# --- step 4: context reset ------------------------------------------------------------------


def test_step4_resets_with_a_handoff_note_above_the_threshold(tmp_path: Path) -> None:
    def script(turn: int) -> Message:
        if model.tool_choices[-1] == "none":
            return _done(f"handoff note {turn}")
        call = tool_call(f"c{turn}", "write_file", path="PROGRESS.md", content=f"at turn {turn}")
        return {"role": "assistant", "content": "x" * 400, "tool_calls": [call]}

    model = ScriptedModel(script)
    config = _config(caps={"max_turns": 15}, context={"max_tokens": 2000, "reset_at_fraction": 0.5})
    summary = step4_context_reset.run_step(_prepare(tmp_path, config, model))
    assert summary["stop_reason"] == "cap_turns"
    handoffs = [i for i, choice in enumerate(model.tool_choices) if choice == "none"]
    assert handoffs and summary["context_resets"] == len(handoffs)
    first = handoffs[0]
    assert model.seen[first][-1] == step4_context_reset.HANDOFF_REQUEST
    after = model.seen[first + 1]  # the call right after the reset
    assert [m["role"] for m in after] == ["system", "user", "user"]
    assert after[0]["content"] == step3_state_on_disk.SYSTEM_PROMPT
    assert f"at turn {first - 1}" in after[1]["content"]  # the files, read again
    assert after[2]["content"] == f"Handoff from your previous context:\n\nhandoff note {first}"
    resets = [
        r for r in _rows(tmp_path / "logs" / "t" / "tools.jsonl") if r["tool"] == "_context_reset"
    ]
    assert len(resets) == len(handoffs)
    assert all(r["tokens_before"] > 1000 > r["tokens_after"] for r in resets)
    assert resets[0]["turn"] == first + 1
    calls = _rows(tmp_path / "logs" / "t" / "calls.jsonl")
    assert not any(c["truncated"] for c in calls)  # the reset came first; nothing was dropped


def test_step4_no_reset_under_the_threshold(tmp_path: Path) -> None:
    model = ScriptedModel(_script(lambda t: _write(t, "solved.py"), lambda t: _done()))
    summary = step4_context_reset.run_step(_prepare(tmp_path, _config(), model))
    assert summary["stop_reason"] == "done_tests_pass"
    assert summary["context_resets"] == 0
    assert model.tool_choices == [None, None]


# --- step 5: verifier -----------------------------------------------------------------------


class SpanTracer(NoTracer):
    """Records child spans and what each one closed with."""

    def __init__(self) -> None:
        self.children: list[str] = []
        self.closed: list[dict[str, Any]] = []

    def child(self, name: str) -> NoTracer:
        self.children.append(name)
        return self

    def close(self, output: dict[str, Any]) -> None:
        self.closed.append(output)


def _verdict(approve: bool, findings: list[str] | None = None) -> Message:
    call = tool_call("vv", "submit_verdict", approve=approve, findings=findings or [])
    return {"role": "assistant", "content": "", "tool_calls": [call]}


def _verifier_model(verdicts: list[str | Message], misbehave: bool = False) -> ScriptedModel:
    """Builder: writes solved.py, then stops (every time it is asked). Verifier: writes a
    check under .verify/ (and, if misbehave, edits solved.py and adds extra.txt), runs it, then
    answers with the next verdict: a submit_verdict call (a Message) or plain text (a str)."""
    state = {"verifier_turn": 0, "verdicts": 0}

    def script(turn: int) -> Message:
        prompt = model.seen[-1]
        if prompt[0]["content"] != step5_verifier.VERIFIER_PROMPT:
            state["verifier_turn"] = 0
            wrote = any("solved.py" in str(m.get("content")) for m in prompt if m["role"] == "tool")
            return _done("Done.") if wrote else _write(turn, "solved.py", "ok = True\n")
        state["verifier_turn"] += 1
        if state["verifier_turn"] == 1:
            calls = [tool_call("v1", "write_file", path=".verify/check.py", content="print(1)\n")]
            if misbehave:
                calls.append(tool_call("v2", "write_file", path="solved.py", content="broken\n"))
                calls.append(tool_call("v3", "write_file", path="extra.txt", content="x\n"))
            return {"role": "assistant", "content": "", "tool_calls": calls}
        if state["verifier_turn"] == 2:
            call = tool_call("v4", "run_shell", command="python .verify/check.py")
            return {"role": "assistant", "content": "", "tool_calls": [call]}
        verdict = verdicts[min(state["verdicts"], len(verdicts) - 1)]
        state["verdicts"] += 1
        return _done(verdict) if isinstance(verdict, str) else verdict

    model = ScriptedModel(script)
    return model


def test_step5_verifier_approves_and_its_changes_are_restored(tmp_path: Path) -> None:
    model = _verifier_model([_verdict(True)], misbehave=True)
    tracer = SpanTracer()
    run = _prepare(tmp_path, _config(), model, tracer=tracer)
    summary = step5_verifier.run_step(run)
    assert summary["stop_reason"] == "done_verified"
    assert (summary["verifications"], summary["approvals"]) == (1, 1)
    ws = run.workspace
    assert (ws / "solved.py").read_text() == "ok = True\n"  # the verifier's edit is undone
    assert not (ws / "extra.txt").exists() and not (ws / ".verify").exists()
    assert git(ws, "status", "--porcelain") == ""
    log = git(ws, "log", "--format=%s").splitlines()
    assert log == [  # no verifier commits left
        "turn 1",
        "harness: PROGRESS.md and features.json",
        "base: spec and visible_tests",
    ]
    assert summary["commits"] == [git(ws, "rev-parse", "HEAD")]
    tools = _rows(tmp_path / "logs" / "t" / "tools.jsonl")
    restore = [r for r in tools if r["tool"] == "_verifier_restore"]
    assert restore == [
        {
            "role": "verifier",
            "turn": 5,
            "tool": "_verifier_restore",
            "restored": ["extra.txt", "solved.py"],
        }
    ]
    calls = _rows(tmp_path / "logs" / "t" / "calls.jsonl")
    assert [c.get("role", "builder") for c in calls] == ["builder"] * 2 + ["verifier"] * 3
    assert tracer.children == ["verifier 1"]
    assert tracer.closed[0]["approve"] is True
    first = model.seen[2]  # the verifier's first call: a fresh context
    assert [m["role"] for m in first] == ["system", "user"]
    verdict_rows = [r for r in tools if r["tool"] == "submit_verdict"]
    assert [(r["role"], r["ok"]) for r in verdict_rows] == [("verifier", True)]


def test_step5_only_the_verifier_is_offered_submit_verdict(tmp_path: Path) -> None:
    verdicts: list[str | Message] = [_verdict(False, ["no save()"]), _verdict(True)]
    model = _verifier_model(verdicts)
    summary = step5_verifier.run_step(_prepare(tmp_path, _config(), model))
    assert summary["stop_reason"] == "done_verified"
    for seen, names in zip(model.seen, model.tool_names, strict=True):
        is_verifier = seen[0]["content"] == step5_verifier.VERIFIER_PROMPT
        assert ("submit_verdict" in names) == is_verifier
    assert "submit_verdict" in step5_verifier.VERIFIER_PROMPT


def test_step5_rejection_sends_the_findings_to_the_builder(tmp_path: Path) -> None:
    verdicts: list[str | Message] = [
        _verdict(False, ["R2 ledger is empty.", "no save()"]),
        _verdict(True),
    ]
    model = _verifier_model(verdicts)
    summary = step5_verifier.run_step(_prepare(tmp_path, _config(), model))
    assert summary["stop_reason"] == "done_verified"
    assert (summary["verifications"], summary["approvals"]) == (2, 1)
    builder_after = model.seen[5]  # the builder's call right after the first verdict
    assert builder_after[-1] == {
        "role": "user",
        "content": (
            "A separate verifier rejected the work: R2 ledger is empty; no save(). Continue."
        ),
    }


def test_step5_no_verdict_after_the_reminder_is_a_rejection(tmp_path: Path) -> None:
    model = _verifier_model(["Looks fine to me."])
    config = _config(caps={"max_turns": 11})
    summary = step5_verifier.run_step(_prepare(tmp_path, config, model))
    # Builder 2 calls, verifier 4 (two checks, text, reminder, text), builder 1, verifier 4.
    assert summary["stop_reason"] == "cap_turns"
    assert (summary["verifications"], summary["approvals"]) == (2, 0)
    assert model.seen[5][-2:] == [
        {"role": "assistant", "content": "Looks fine to me."},
        {"role": "user", "content": "Give your verdict by calling submit_verdict."},
    ]
    reminders = [s for s in model.seen if s[-1] == step5_verifier.VERDICT_REMINDER]
    assert len(reminders) == 2  # one per verification
    assert model.seen[6][-1]["content"] == (
        "A separate verifier rejected the work: verifier gave no verdict. Continue."
    )


def test_step5_one_reminder_then_the_verdict_counts(tmp_path: Path) -> None:
    model = _verifier_model(["All good.", _verdict(True)])
    summary = step5_verifier.run_step(_prepare(tmp_path, _config(), model))
    assert summary["stop_reason"] == "done_verified"
    assert (summary["verifications"], summary["approvals"]) == (1, 1)
    assert model.seen[5][-1] == step5_verifier.VERDICT_REMINDER
    assert model.calls == 6  # builder 2, verifier 4


def test_step5_a_malformed_verdict_is_refused_and_the_verifier_goes_on(tmp_path: Path) -> None:
    bad = tool_call("vb", "submit_verdict", approve="yes", findings=[])
    model = _verifier_model(
        [{"role": "assistant", "content": "", "tool_calls": [bad]}, _verdict(True)]
    )
    summary = step5_verifier.run_step(_prepare(tmp_path, _config(), model))
    assert summary["stop_reason"] == "done_verified"
    assert summary["tool_arg_errors"] == 1
    assert model.seen[5][-1] == {
        "role": "tool",
        "tool_call_id": "vb",
        "content": step5_verifier.VERDICT_REFUSED,
    }


FORCED = {"type": "function", "function": {"name": "submit_verdict"}}


def test_step5_turn_cap_forces_a_verdict_call_that_approves(tmp_path: Path) -> None:
    model = _verifier_model([_verdict(True)])
    config = _config(verifier={"max_turns": 2})
    summary = step5_verifier.run_step(_prepare(tmp_path, config, model))
    # Builder 2 calls, verifier 2 (its cap, still checking), then the forced verdict call.
    assert summary["stop_reason"] == "done_verified"
    assert (summary["verifications"], summary["approvals"]) == (1, 1)
    assert model.calls == 5
    assert model.seen[4][-1] == step5_verifier.VERDICT_FORCED
    assert model.seen[4][-1]["content"] == (
        "Your checking budget is used up. Give your verdict now by calling submit_verdict."
    )
    assert model.tool_choices == [None] * 4 + [FORCED]
    for seen, names in zip(model.seen, model.tool_names, strict=True):  # builder never gets it
        assert ("submit_verdict" in names) == (seen[0]["content"] == step5_verifier.VERIFIER_PROMPT)
    calls = _rows(tmp_path / "logs" / "t" / "calls.jsonl")
    assert [c.get("role", "builder") for c in calls] == ["builder"] * 2 + ["verifier"] * 3
    tools = _rows(tmp_path / "logs" / "t" / "tools.jsonl")
    verdict_rows = [r for r in tools if r["tool"] == "submit_verdict"]
    assert [(r["role"], r["ok"], r["forced"]) for r in verdict_rows] == [("verifier", True, True)]


def test_step5_forced_verdict_can_reject(tmp_path: Path) -> None:
    model = _verifier_model([_verdict(False, ["no save()"]), _verdict(True)])
    config = _config(verifier={"max_turns": 2})
    summary = step5_verifier.run_step(_prepare(tmp_path, config, model))
    assert summary["stop_reason"] == "done_verified"
    assert (summary["verifications"], summary["approvals"]) == (2, 1)
    assert model.seen[5][-1]["content"] == (
        "A separate verifier rejected the work: no save(). Continue."
    )
    assert [i for i, c in enumerate(model.tool_choices) if c == FORCED] == [4, 8]


def test_step5_forced_call_without_a_verdict_is_no_verdict(tmp_path: Path) -> None:
    model = _verifier_model(["Still checking."])
    config = _config(verifier={"max_turns": 2}, caps={"max_turns": 6})
    summary = step5_verifier.run_step(_prepare(tmp_path, config, model))
    # Builder 2, verifier 2, forced call (plain text), builder 1, verifier stopped by the run cap.
    assert summary["stop_reason"] == "cap_turns"
    assert (summary["verifications"], summary["approvals"]) == (2, 0)
    assert model.tool_choices[4] == FORCED
    assert "verifier gave no verdict" in model.seen[5][-1]["content"]
    assert step5_verifier.VERDICT_REMINDER not in model.seen[4]  # the cap path, not the reminder


def test_step5_run_cap_stops_before_the_forced_call(tmp_path: Path) -> None:
    model = _verifier_model([_verdict(True)])
    config = _config(verifier={"max_turns": 2}, caps={"max_turns": 4})
    summary = step5_verifier.run_step(_prepare(tmp_path, config, model))
    assert summary["stop_reason"] == "cap_turns"
    assert model.calls == 4 and FORCED not in model.tool_choices


class FakeSpan:
    """Stands in for a Langfuse observation."""

    def __init__(self, name: str) -> None:
        self.name, self.kids, self.ended = name, [], False
        self.output: Any = None

    def start_observation(self, name: str, **kw: Any) -> FakeSpan:
        self.kids.append(FakeSpan(name))
        return self.kids[-1]

    def update(self, **kw: Any) -> None:
        self.output = kw.get("output", self.output)

    def end(self) -> None:
        self.ended = True


def test_langfuse_child_spans_nest_under_one_verifier_span() -> None:
    tracer = LangfuseTracer.__new__(LangfuseTracer)
    tracer.root, tracer.model_id, tracer.trace_id = FakeSpan("run"), "m", "t"  # type: ignore[assignment]
    child = tracer.child("verifier 1")
    child.end_model(child.start_model(3, []), None, 0.0, "x")
    child.close({"approve": True})
    span = tracer.root.kids[0]  # type: ignore[attr-defined]
    assert span.name == "verifier 1" and span.ended and span.output == {"approve": True}
    assert [k.name for k in span.kids] == ["model turn 3"]
    assert not tracer.root.ended  # type: ignore[attr-defined]


def test_read_verdict_is_defensive() -> None:
    read = step5_verifier.read_verdict
    assert read('{"approve": true, "findings": ["a {b}"]}') == (True, ["a {b}"])
    assert read('{"approve": false}') == (False, [])
    assert read('{"approve": "yes", "findings": []}') is None
    assert read('{"approve": false, "findings": "one"}') is None
    assert read('{"approve": false, "findings": [1]}') is None
    assert read("not json") is None
    assert read("[]") is None


@pytest.mark.skipif(sys.platform != "darwin", reason="step configs use the macOS sandbox")
@pytest.mark.parametrize("step", [2, 3, 4, 5, 6])
def test_dry_run_of_each_step_completes(tmp_path: Path, step: int) -> None:
    cfg = CONFIGS / "spec" / "smoke" / f"smoke-step{step}-haiku-5.5.yaml"
    argv = ["run", "--config", str(cfg), "--name", "dry", "--dry-run"]
    argv += ["--runs-dir", str(tmp_path / "logs"), "--workspace-root", str(tmp_path / "ws")]
    assert main(argv) == 0
    summary = json.loads((tmp_path / "logs" / "dry" / "summary.json").read_text())
    assert summary["step"].startswith(f"step{step}_")
    assert summary["stop_reason"] == "cap_turns"  # the dry-run script never passes the tests
