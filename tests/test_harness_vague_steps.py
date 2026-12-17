"""The vague-task ladder V2-V6 (task.mode vague, steps 2-6) end to end with the scripted fake
model, on a tiny fake repo holding spec_vague/ only. The shell runs unsandboxed."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from harness.cli import prepare_run
from harness.core.config import Prices, RunConfig, parse_config
from harness.core.context import Message
from harness.core.model import ScriptedModel, tool_call
from harness.core.run import Run
from harness.core.staging import require_visible_tests
from harness.core.tools import Tools
from harness.core.workspace import git
from harness.steps import (
    planner,
    step1_naive,
    step2_keep_going,
    step3_state_on_disk,
    step4_context_reset,
    step5_verifier,
    step6_orchestrator,
)

ZERO = Prices(0.0, 0.0, 0.0)
SPEC_MD = """# City spec

## Map and buildings

Read the map. Ids in reading order.

## Money

Rent is 500 cents a week.

## Acceptance criteria

- The treasury collects tax every week.
- Both banks lend.
"""


def _fake_repo(root: Path) -> Path:
    (root / "spec_vague").mkdir(parents=True)
    (root / "spec_vague" / "BRIEF.md").write_text("# Brief\n\nA small city.\n")
    (root / "spec_vague" / "INTERFACE.md").write_text("# Interface\n\nimport city\n")
    (root / "hidden_tests").mkdir()
    (root / "hidden_tests" / "test_secret.py").write_text("SECRET = 1\n")
    return root


def _config(step: str, **overrides: Any) -> RunConfig:
    raw: dict[str, Any] = {
        "step": step,
        "task": {"mode": "vague", "visible_tests": False},
        "model": {"id": "fake/scripted", "provider_order": ["none"]},
        "shell": {"python_venv": False, "sandbox": False},
    }
    raw.update(overrides)
    return parse_config(raw)


def _prepare(tmp_path: Path, config: RunConfig, model: ScriptedModel) -> Run:
    repo = _fake_repo(tmp_path / "repo")
    run = prepare_run(
        config, "t", model, ZERO, tmp_path / "logs", repo_root=repo, workspace_root=tmp_path / "ws"
    )
    run.tools = Tools(run.workspace, config.shell, venv_bin=Path(sys.executable).parent)
    return run


def _rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def _calls(*calls: dict[str, Any]) -> Message:
    return {"role": "assistant", "content": "", "tool_calls": list(calls)}


def _done(text: str = "Done.") -> Message:
    return {"role": "assistant", "content": text}


def _verdict(approve: bool, findings: list[str] | None = None) -> Message:
    return _calls(tool_call("vv", "submit_verdict", approve=approve, findings=findings or []))


def _role(messages: list[Message]) -> str:
    system = str(messages[0]["content"])
    if system == planner.PLANNER_PROMPT:
        return "planner"
    if step5_verifier.is_verifier(messages):
        return "verifier"
    return "builder"


class Actor:
    """A fake model that plays the planner, the builder and the verifier by the system prompt.

    Planner: writes SPEC.md (unless `spec` is None) and a stray scratch file, then stops.
    Builder: writes city.py once per context, then stops. Verifier: the next verdict.
    A call with tool_choice "none" (a handoff note) gets "note <n>"."""

    def __init__(self, verdicts: list[Message] | None = None, spec: str | None = SPEC_MD):
        self.verdicts = verdicts or [_verdict(True)]
        self.spec = spec
        self.given = 0
        self.notes = 0
        self.model = ScriptedModel(self.reply)

    def reply(self, turn: int) -> Message:
        seen = self.model.seen[-1]
        if self.model.tool_choices[-1] == "none":
            self.notes += 1
            return _done(f"note {self.notes}")
        role = _role(seen)
        acted = any(m["role"] == "tool" for m in seen)
        if role == "planner":
            if acted or self.spec is None:
                return _done("Planned.")
            spec = tool_call("p1", "write_file", path="SPEC.md", content=self.spec)
            stray = tool_call("p2", "write_file", path="scratch.py", content="x = 1\n")
            return _calls(spec, stray)
        if role == "verifier":
            verdict = self.verdicts[min(self.given, len(self.verdicts) - 1)]
            self.given += 1
            return verdict
        if acted:
            return _done("Built.")
        return _calls(tool_call(f"b{turn}", "write_file", path="city.py", content=f"# {turn}\n"))


def test_vague_mode_is_allowed_for_every_step_but_spec_without_tests_is_not() -> None:
    for step in (2, 3, 4, 5, 6):
        require_visible_tests(_config("x"), step)  # no error
    no_tests = parse_config(
        {"model": {"id": "m", "provider_order": ["p"]}, "task": {"visible_tests": False}}
    )
    with pytest.raises(ValueError, match="needs visible tests"):
        require_visible_tests(no_tests, 2)


def test_v2_planner_writes_spec_md_only_and_the_builder_builds_it(tmp_path: Path) -> None:
    actor = Actor()
    run = _prepare(tmp_path, _config("step2_keep_going"), actor.model)
    summary = step2_keep_going.run_step(run)
    assert summary["stop_reason"] == "done_unverified"
    assert (summary["spec_written"], summary["planner_turns"]) == (True, 2)
    ws = run.workspace
    assert (ws / "SPEC.md").read_text() == SPEC_MD
    assert not (ws / "scratch.py").exists()  # the planner keeps SPEC.md only
    log = git(ws, "log", "--format=%s").splitlines()
    assert log == ["turn 3", "planner: SPEC.md", "base: brief and interface"]
    planner_first, builder_first = actor.model.seen[0], actor.model.seen[2]
    assert [m["content"] for m in planner_first] == [
        planner.PLANNER_PROMPT,
        step1_naive.FIRST_MESSAGE_NO_TESTS,
    ]
    assert [m["content"] for m in builder_first] == [
        planner.BUILDER_PROMPT,
        step1_naive.FIRST_MESSAGE_NO_TESTS,
    ]
    calls = _rows(tmp_path / "logs" / "t" / "calls.jsonl")
    assert [c.get("role", "builder") for c in calls] == ["planner"] * 2 + ["builder"] * 2
    tools = _rows(tmp_path / "logs" / "t" / "tools.jsonl")
    plan = next(r for r in tools if r["tool"] == "_planner")
    assert plan["restored"] == ["scratch.py"] and plan["features"] == 2


def test_v2_planner_gets_one_reminder_when_it_stops_without_spec_md(tmp_path: Path) -> None:
    actor = Actor(spec=None)
    summary = step2_keep_going.run_step(
        _prepare(tmp_path, _config("step2_keep_going"), actor.model)
    )
    assert summary["stop_reason"] == "done_unverified"
    assert summary["spec_written"] is False
    assert actor.model.seen[1][-1] == planner.PLANNER_REMINDER
    assert sum(1 for s in actor.model.seen if s[-1] == planner.PLANNER_REMINDER) == 1


def test_v2_planner_turn_cap_hands_over_and_a_run_cap_ends_the_run(tmp_path: Path) -> None:
    actor = Actor()
    config = _config("step2_keep_going", planner={"max_turns": 1})
    summary = step2_keep_going.run_step(_prepare(tmp_path / "a", config, actor.model))
    assert summary["planner_turns"] == 1 and summary["spec_written"] is True
    assert summary["stop_reason"] == "done_unverified"
    capped = Actor()
    config = _config("step2_keep_going", caps={"max_turns": 1})
    summary = step2_keep_going.run_step(_prepare(tmp_path / "b", config, capped.model))
    assert summary["stop_reason"] == "cap_turns" and capped.model.calls == 1


def test_spec_md_sections_give_features_and_the_contract(tmp_path: Path) -> None:
    (tmp_path / "SPEC.md").write_text(SPEC_MD)
    assert planner.features_from_spec_md(tmp_path) == [
        {"id": "F1", "title": "Map and buildings", "passes": False},
        {"id": "F2", "title": "Money", "passes": False},
    ]
    assert planner.acceptance_criteria(tmp_path) == (
        "- The treasury collects tax every week.\n- Both banks lend."
    )
    (tmp_path / "SPEC.md").write_text("# Spec\n\nNo sections.\n")
    assert planner.features_from_spec_md(tmp_path) == []
    assert planner.acceptance_criteria(tmp_path) == planner.NO_CRITERIA


def test_v3_state_files_come_from_spec_md_and_are_shown(tmp_path: Path) -> None:
    actor = Actor()
    run = _prepare(tmp_path, _config("step3_state_on_disk"), actor.model)
    summary = step3_state_on_disk.run_step(run)
    assert summary["stop_reason"] == "done_unverified"
    features = json.loads((run.workspace / "features.json").read_text())
    assert [f["title"] for f in features] == ["Map and buildings", "Money"]
    system, head = actor.model.seen[2]
    assert system["content"] == planner.BUILDER_PROMPT + planner.STATE_FILES_PROMPT
    assert head["content"].startswith(step1_naive.FIRST_MESSAGE_NO_TESTS)
    assert '"title": "Money"' in head["content"]
    assert "pytest" not in system["content"] + head["content"]


def test_v4_reset_asks_for_a_note_without_tests(tmp_path: Path) -> None:
    def script(turn: int) -> Message:
        if model.tool_choices[-1] == "none":
            return _done(f"handoff {turn}")
        if _role(model.seen[-1]) == "planner":
            if any(m["role"] == "tool" for m in model.seen[-1]):
                return _done()
            return _calls(tool_call("p", "write_file", path="SPEC.md", content=SPEC_MD))
        call = tool_call(f"c{turn}", "write_file", path="PROGRESS.md", content=f"at {turn}")
        return {"role": "assistant", "content": "x" * 400, "tool_calls": [call]}

    model = ScriptedModel(script)
    config = _config(
        "step4_context_reset",
        caps={"max_turns": 16},
        context={"max_tokens": 2600, "reset_at_fraction": 0.5},
    )
    summary = step4_context_reset.run_step(_prepare(tmp_path, config, model))
    assert summary["stop_reason"] == "cap_turns"
    assert summary["context_resets"] >= 1 and summary["spec_written"] is True
    first = model.tool_choices.index("none")
    assert model.seen[first][-1] == step4_context_reset.HANDOFF_REQUEST_VAGUE
    after = model.seen[first + 1]
    assert after[0]["content"] == planner.BUILDER_PROMPT + planner.STATE_FILES_PROMPT
    assert after[2]["content"].startswith("Handoff from your previous context:")


def test_v5_verifier_gets_the_contract_and_a_rejection_goes_back(tmp_path: Path) -> None:
    actor = Actor([_verdict(False, ["tax is never collected"]), _verdict(True)])
    run = _prepare(tmp_path, _config("step5_verifier"), actor.model)
    summary = step5_verifier.run_step(run)
    assert summary["stop_reason"] == "done_verified"
    assert (summary["verifications"], summary["approvals"]) == (2, 1)
    roles = [_role(s) for s in actor.model.seen]
    assert roles == ["planner"] * 2 + ["builder"] * 2 + ["verifier", "builder", "verifier"]
    verifier = actor.model.seen[4]
    assert [m["role"] for m in verifier] == ["system", "user"]  # nothing of the builder's
    system = verifier[0]["content"]
    assert system.startswith(step5_verifier.VERIFIER_PROMPT_VAGUE)
    assert system.endswith("- The treasury collects tax every week.\n- Both banks lend.")
    assert "365 days" in system and "end to end" in system
    assert verifier[1]["content"] == step1_naive.FIRST_MESSAGE_NO_TESTS
    assert actor.model.seen[5][-1]["content"] == (
        "A separate verifier rejected the work: tax is never collected. Continue."
    )
    for seen, names in zip(actor.model.seen, actor.model.tool_names, strict=True):
        assert ("submit_verdict" in names) == (_role(seen) == "verifier")


def test_v6_one_worker_per_feature_then_one_verification(tmp_path: Path) -> None:
    actor = Actor([_verdict(True)])
    run = _prepare(tmp_path, _config("step6_orchestrator"), actor.model)
    summary = step6_orchestrator.run_step(run)
    assert summary["stop_reason"] == "done_verified"
    assert (summary["workers"], summary["features"]) == (2, 2)
    assert (summary["verifications"], summary["approvals"]) == (1, 1)
    roles = [_role(s) for s in actor.model.seen]
    assert roles == ["planner"] * 2 + ["builder"] * 5 + ["verifier"]
    worker1 = actor.model.seen[2]
    assert worker1[-1]["content"] == (
        "You are worker 1 of 2. Your feature: F1, Map and buildings (its section in SPEC.md)."
        " Build only this feature on top of what exists, check that it works, then stop."
    )
    note_call = actor.model.seen[4]
    assert note_call[-1] == step6_orchestrator.FEATURE_NOTE_REQUEST
    worker2 = actor.model.seen[5]
    assert [m["role"] for m in worker2] == ["system", "user", "user"]
    assert "After feature 1:\nnote 1" in worker2[-1]["content"]
    assert "You are worker 2 of 2. Your feature: F2, Money" in worker2[-1]["content"]
    assert summary["handoff_notes"] == ["note 1"]


def test_v6_without_sections_one_worker_builds_the_whole_spec(tmp_path: Path) -> None:
    actor = Actor(spec="# Spec\n\nEverything in one place.\n")
    summary = step6_orchestrator.run_step(
        _prepare(tmp_path, _config("step6_orchestrator"), actor.model)
    )
    assert summary["stop_reason"] == "done_verified"
    assert (summary["workers"], summary["features"]) == (1, 1)
    assert "Your feature: F1, everything in SPEC.md" in actor.model.seen[2][-1]["content"]
