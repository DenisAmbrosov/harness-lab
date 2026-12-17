"""Step 6, the orchestrator, with the scripted fake model on the fake staged repo of
test_harness_stages.py: stage 1 needs `solved.py`, stage 2 `cr1.py`, stage 3 `cr2.py`."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from test_harness_stages import ARRIVAL_1, ARRIVAL_2, NEEDED, _done, _prepare, _rows

from harness.core.config import parse_config
from harness.core.context import Message
from harness.core.model import ScriptedModel, tool_call
from harness.core.run import Run
from harness.steps import step3_state_on_disk, step5_verifier, step6_orchestrator
from harness.steps.step6_orchestrator import NOTE_REQUEST

VERIFIER = step5_verifier.VERIFIER_PROMPT


def _verdict(approve: bool, findings: list[str] | None = None) -> Message:
    call = tool_call("vv", "submit_verdict", approve=approve, findings=findings or [])
    return {"role": "assistant", "content": "", "tool_calls": [call]}


APPROVE = _verdict(True)


def _is_note_request(prompt: list[Message]) -> bool:
    return prompt[-1] == NOTE_REQUEST


def _orchestrated(
    verdicts: list[Message] | None = None, padding: int = 0
) -> tuple[ScriptedModel, list[Run]]:
    """Worker: writes the file its stage needs, then stops; asked for a note, it answers
    "note of stage N". Verifier: answers the next verdict (default: approve). With `padding`, a
    worker after stage 1 never stops: it keeps writing replies that long, to fill the context."""
    holder: list[Run] = []
    left = list(verdicts or [])

    def script(turn: int) -> Message:
        prompt = model.seen[-1]
        if prompt[0]["content"] == VERIFIER:
            return left.pop(0) if left else APPROVE
        run = holder[0]
        if _is_note_request(prompt):
            return _done(f"note of stage {run.stage}")
        if model.tool_choices[-1] == "none":  # step 4's reset inside a stage
            return _done(f"reset note at stage {run.stage}")
        target = NEEDED[run.stage - 1]
        if (run.workspace / target).exists() and (not padding or run.stage == 1):
            return _done()
        if (run.workspace / target).exists():
            call = tool_call(f"p{turn}", "write_file", path=f"pad{turn}.txt", content="x")
            return {"role": "assistant", "content": "x" * padding, "tool_calls": [call]}
        call = tool_call(f"c{turn}", "write_file", path=target, content="x = 1\n")
        return {"role": "assistant", "content": f"turn {turn}", "tool_calls": [call]}

    model = ScriptedModel(script)
    return model, holder


def _run(tmp_path: Path, model: ScriptedModel, holder: list[Run], crs: int = 2) -> Any:
    run = _prepare(tmp_path, model, crs)
    holder.append(run)
    return run, step6_orchestrator.run_step(run)


def _worker_starts(model: ScriptedModel) -> list[list[Message]]:
    """The first call of every worker: a context of system prompt, head and (later) a brief."""
    starts = []
    for seen in model.seen:
        fresh = len(seen) <= 3 and seen[0]["content"] == step3_state_on_disk.SYSTEM_PROMPT
        if fresh and not _is_note_request(seen) and all(m["role"] != "assistant" for m in seen):
            starts.append(seen)
    return starts


def test_each_stage_gets_a_fresh_worker_with_all_notes_and_the_ticket(tmp_path: Path) -> None:
    model, holder = _orchestrated()
    run, summary = _run(tmp_path, model, holder)
    assert summary["stop_reason"] == "done_verified"
    assert summary["workers"] == 3
    assert summary["handoff_notes"] == ["note of stage 1", "note of stage 2"]
    assert (summary["verifications"], summary["approvals"]) == (3, 3)  # once per stage
    expected = {"change_requests": 2, "stage_released": 3, "stage_passed": 3}
    assert {k: summary[k] for k in expected} == expected
    starts = _worker_starts(model)
    assert [len(seen) for seen in starts] == [2, 3, 3]  # the first worker has no brief
    assert starts[1][2]["content"] == (
        "You take over this workspace from the workers before you. Their handoff notes:\n\n"
        f"After stage 1:\nnote of stage 1\n\n{ARRIVAL_1}"
    )
    assert starts[2][2]["content"] == (
        "You take over this workspace from the workers before you. Their handoff notes:\n\n"
        "After stage 1:\nnote of stage 1\n\nAfter stage 2:\nnote of stage 2\n\n"
        f"{ARRIVAL_2}"
    )
    # The note is asked of the finishing worker, in its own context, without tools.
    asked = [i for i, seen in enumerate(model.seen) if _is_note_request(seen)]
    assert len(asked) == 2 and all(model.tool_choices[i] == "none" for i in asked)
    assert any(m.get("tool_calls") for m in model.seen[asked[0]])
    rows = [r for r in _rows(tmp_path / "logs" / "t" / "tools.jsonl") if r["tool"] == "_hand_over"]
    assert [(r["stage"], r["worker"], r["note"]) for r in rows] == [
        (1, 2, "note of stage 1"),
        (2, 3, "note of stage 2"),
    ]
    assert (run.workspace / "cr2.py").exists()
    assert not (run.workspace / "hidden_tests").exists()
    for seen, names in zip(model.seen, model.tool_names, strict=True):  # workers never get it
        assert ("submit_verdict" in names) == (seen[0]["content"] == VERIFIER)


def test_a_rejection_keeps_the_same_worker(tmp_path: Path) -> None:
    model, holder = _orchestrated(verdicts=[_verdict(False, ["no ledger"])])
    _, summary = _run(tmp_path, model, holder)
    assert summary["stop_reason"] == "done_verified"
    assert summary["workers"] == 3
    assert (summary["verifications"], summary["approvals"]) == (4, 3)
    rejected = next(
        seen for seen in model.seen if "rejected the work: no ledger" in str(seen[-1]["content"])
    )
    assert any(m.get("tool_calls") for m in rejected)  # the worker's history is still there


def test_the_brief_survives_a_context_reset_inside_a_stage(tmp_path: Path) -> None:
    # Workers pad every reply, so step 4 resets the context inside stage 2 (no ticket follows
    # CR1 here, the run ends at the turn cap).
    model, holder = _orchestrated(padding=1200)
    run = _prepare(tmp_path, model, crs=1)
    config = parse_config(
        {
            "model": {"id": "fake/scripted", "provider_order": ["none"]},
            "shell": {"python_venv": False, "sandbox": False},
            "caps": {"max_turns": 40},
            "context": {"max_tokens": 2500, "reset_at_fraction": 0.5},
        }
    )
    run.config = config
    run.budget.caps = config.caps
    holder.append(run)
    summary = step6_orchestrator.run_step(run)
    assert summary["stop_reason"] == "cap_turns"
    assert summary["workers"] == 2 and summary["context_resets"] >= 1
    after_reset = [
        seen
        for seen in model.seen
        if seen[-1]["content"].startswith("Handoff from your previous context:")
        and "note of stage 1" in str(seen[2]["content"])
    ]
    assert after_reset, "a reset in stage 2 keeps the orchestrator's brief"
    assert [m["role"] for m in after_reset[0]] == ["system", "user", "user", "user"]
    assert ARRIVAL_1 in after_reset[0][2]["content"]


def test_without_change_requests_it_is_step_5(tmp_path: Path) -> None:
    model, holder = _orchestrated()
    _, summary = _run(tmp_path, model, holder, crs=0)
    assert summary["stop_reason"] == "done_verified"
    assert summary["workers"] == 1 and summary["handoff_notes"] == []
    assert not any(_is_note_request(seen) for seen in model.seen)


def test_a_cap_during_the_handoff_note_ends_the_run(tmp_path: Path) -> None:
    model, holder = _orchestrated()
    run = _prepare(tmp_path, model)
    run.budget.caps = parse_config(
        {"model": {"id": "fake/scripted", "provider_order": ["none"]}, "caps": {"max_turns": 3}}
    ).caps
    holder.append(run)
    summary = step6_orchestrator.run_step(run)  # write, stop, verify: the note is call 4
    assert summary["stop_reason"] == "cap_turns"
    assert summary["workers"] == 1 and summary["stage_released"] == 1
    assert summary["stage_passed"] == 1
