"""The staged task: change requests released into a workspace one at a time, in every step.

A tiny fake repo with two change requests. Stage 1 passes once the agent writes `solved.py`,
stage 2 needs `cr1.py`, stage 3 needs `cr2.py`. CR1 retires one stage-1 test."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from harness.cli import main, prepare_run
from harness.core import stages
from harness.core.config import Prices, RunConfig, parse_config
from harness.core.context import Message
from harness.core.model import ScriptedModel, dry_run_script, tool_call
from harness.core.run import Run
from harness.core.tools import Tools
from harness.core.workspace import assert_isolated, create_workspace, git
from harness.steps import (
    step1_naive,
    step2_keep_going,
    step3_state_on_disk,
    step4_context_reset,
    step5_verifier,
    step6_orchestrator,
)

ZERO = Prices(0.0, 0.0, 0.0)
REPO_ROOT = Path(__file__).parents[1]

VISIBLE_TEST = """from pathlib import Path

import pytest


def test_solved() -> None:
    assert Path("solved.py").exists()


@pytest.mark.skipif(False, reason="never skipped")
def test_old_rule() -> None:
    assert True


def test_always() -> None:
    assert True
"""
CR_TEST = """from pathlib import Path


def test_cr{k}() -> None:
    assert Path("cr{k}.py").exists()
"""
NEEDED = ("solved.py", "cr1.py", "cr2.py")  # the file each stage's tests need
LEAK_PARTS = {"hidden_tests", "reference", "stages", "crosscheck", "experiment"}


def _write_file(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _fake_repo(root: Path, crs: int = 2) -> Path:
    files = {
        "spec/CITY.md": "# Fake city\n\n**R1. Load.** Read the map.\n",
        "visible_tests/test_fake.py": VISIBLE_TEST,
        "hidden_tests/test_secret.py": "SECRET = 'hidden bytes'\n",
        "reference/city/engine.py": "ENGINE = 1\n",
    }
    for k in range(1, crs + 1):
        files[f"spec/changes/CR{k}.md"] = f"# CR{k}\n\nWrite cr{k}.py.\n"
        files[f"stages/cr{k}/visible_tests/cr{k}/test_cr{k}.py"] = CR_TEST.format(k=k)
    if crs:
        files["spec/changes/CR1-example.json"] = '{"example": 1}\n'
        files["stages/cr1/retired.txt"] = (
            "# rules CR1 replaces\n"
            "test_fake.py::test_old_rule\n"
            "test_fake.py::test_not_there\n"  # a missing name: skipped
            "test_missing.py::test_x\n"  # a missing file: skipped
        )
    for rel, text in files.items():
        _write_file(root, rel, text)
    return root


def _config(**overrides: Any) -> RunConfig:
    raw: dict[str, Any] = {
        "model": {"id": "fake/scripted", "provider_order": ["none"]},
        "shell": {"python_venv": False, "sandbox": False},
    }
    raw.update(overrides)
    return parse_config(raw)


def _prepare(tmp_path: Path, model: ScriptedModel, crs: int = 2, visible_tests: bool = True) -> Run:
    repo = _fake_repo(tmp_path / "repo", crs)
    config = _config(task={"visible_tests": visible_tests})
    run = prepare_run(
        config, "t", model, ZERO, tmp_path / "logs", repo_root=repo, workspace_root=tmp_path / "ws"
    )
    # `python` with pytest on PATH, as the run's own venv would give it.
    run.tools = Tools(run.workspace, config.shell, venv_bin=Path(sys.executable).parent)
    return run


def _rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def _done(text: str = "Done.") -> Message:
    return {"role": "assistant", "content": text}


def _builder(lazy: int = 0) -> tuple[ScriptedModel, list[Run]]:
    """Builder: writes the file the current stage needs, then stops. At stage `lazy` it first
    stops once without writing. Verifier (step 5): approves at once. Returns (model, holder):
    put the run in the holder before running."""
    holder: list[Run] = []
    state = {"lazy": lazy}

    def script(turn: int) -> Message:
        if model.seen[-1][0]["content"] == step5_verifier.VERIFIER_PROMPT:
            call = tool_call("vv", "submit_verdict", approve=True, findings=[])
            return {"role": "assistant", "content": "", "tool_calls": [call]}
        run = holder[0]
        target = NEEDED[run.stage - 1]
        if (run.workspace / target).exists():
            return _done()
        if run.stage == state["lazy"]:
            state["lazy"] = 0
            return _done("Done early.")
        call = tool_call(f"c{turn}", "write_file", path=target, content="x = 1\n")
        return {"role": "assistant", "content": f"turn {turn}", "tool_calls": [call]}

    model = ScriptedModel(script)
    return model, holder


def _run_step(tmp_path: Path, step: Callable[[Run], dict[str, Any]], lazy: int = 0) -> Any:
    model, holder = _builder(lazy)
    run = _prepare(tmp_path, model)
    holder.append(run)
    return run, model, step(run)


ARRIVAL_1 = (
    "Change request 1 has arrived: spec/changes/CR1.md. New visible tests: visible_tests/cr1/."
    " 1 visible test of rules it replaces was removed."
)
ARRIVAL_2 = (
    "Change request 2 has arrived: spec/changes/CR2.md. New visible tests: visible_tests/cr2/."
)
ALL_STEPS = {
    1: step1_naive.run_step,
    2: step2_keep_going.run_step,
    3: step3_state_on_disk.run_step,
    4: step4_context_reset.run_step,
    5: step5_verifier.run_step,
}
DONE = {1: "no_tool_calls", 2: "done_tests_pass", 3: "done_tests_pass", 4: "done_tests_pass"}
DONE[5] = "done_verified"


def _files(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and not {".git", "__pycache__", ".pytest_cache"} & set(p.parts)
    }


def _assert_no_leak(workspace: Path, repo: Path) -> None:
    hidden = {p.read_bytes() for p in (repo / "hidden_tests").rglob("*") if p.is_file()}
    for path in workspace.rglob("*"):
        rel = path.relative_to(workspace)
        assert not LEAK_PARTS & set(rel.parts), rel
        if path.is_file() and ".git" not in rel.parts:
            assert path.read_bytes() not in hidden, rel


# --- stages.py ------------------------------------------------------------------------------


def test_change_requests_counts_contiguous_tickets(tmp_path: Path) -> None:
    assert stages.change_requests(tmp_path) == 0
    for k in (1, 2, 4):
        _write_file(tmp_path, f"spec/changes/CR{k}.md", "x")
    _write_file(tmp_path, "spec/changes/CR3-example.json", "x")  # a companion is not a ticket
    assert stages.change_requests(tmp_path) == 2


def test_release_copies_ticket_companions_and_tests_and_retires(tmp_path: Path) -> None:
    repo = _fake_repo(tmp_path / "repo")
    ws = tmp_path / "ws"
    create_workspace(repo, ws)
    rel = stages.release(repo, ws, 1)
    assert rel == stages.Release(1, "spec/changes/CR1.md", "visible_tests/cr1/", retired=1)
    assert sorted(p.name for p in (ws / "spec" / "changes").iterdir()) == [
        "CR1-example.json",
        "CR1.md",
    ]
    assert (ws / "visible_tests" / "cr1" / "test_cr1.py").is_file()
    remaining = (ws / "visible_tests" / "test_fake.py").read_text()
    assert "test_old_rule" not in remaining and "skipif" not in remaining  # decorator too
    assert "def test_solved" in remaining and "def test_always" in remaining
    assert not (ws / "visible_tests" / "test_missing.py").exists()
    assert stages.released(ws) == 1
    assert_isolated(ws, released=1)
    with pytest.raises(AssertionError, match="unreleased change request"):
        assert_isolated(ws, released=0)


def test_visible_suite_equals_a_workspace_after_the_same_releases(tmp_path: Path) -> None:
    repo = _fake_repo(tmp_path / "repo")
    ws = tmp_path / "ws"
    create_workspace(repo, ws)
    for stage in (1, 2, 3):
        if stage > 1:
            stages.release(repo, ws, stage - 1)
        suite = stages.visible_suite(repo, stage, tmp_path / f"suite{stage}")
        assert _files(suite) == _files(ws / "visible_tests"), stage


def test_arrival_message_wording() -> None:
    two = stages.Release(2, "spec/changes/CR2.md", "visible_tests/cr2/", retired=0)
    assert stages.arrival_message(two) == ARRIVAL_2
    one = stages.Release(1, "spec/changes/CR1.md", "visible_tests/cr1/", retired=1)
    assert stages.arrival_message(one) == ARRIVAL_1
    three = stages.Release(3, "spec/changes/CR3.md", "visible_tests/cr3/", retired=3)
    assert stages.arrival_message(three).endswith(
        " 3 visible tests of rules it replaces were removed."
    )


def test_fresh_workspace_has_no_changes_stages_or_hidden_tests(tmp_path: Path) -> None:
    repo = _fake_repo(tmp_path / "repo")
    ws = tmp_path / "ws"
    create_workspace(repo, ws)
    assert set(_files(ws)) == {
        ".gitignore",
        "pytest.ini",
        "spec/CITY.md",
        "visible_tests/test_fake.py",
    }
    _assert_no_leak(ws, repo)


# --- every step -----------------------------------------------------------------------------


@pytest.mark.parametrize("step", [1, 2, 3, 4, 5])
def test_passing_stages_release_each_change_request_then_finish(tmp_path: Path, step: int) -> None:
    run, model, summary = _run_step(tmp_path, ALL_STEPS[step])
    assert summary["stop_reason"] == DONE[step]
    verifier = step5_verifier.VERIFIER_PROMPT
    builder = [seen for seen in model.seen if seen[0]["content"] != verifier][-1]
    arrivals = [m["content"] for m in builder if m["content"] in (ARRIVAL_1, ARRIVAL_2)]
    assert arrivals == [ARRIVAL_1, ARRIVAL_2]  # one message each, in order
    ws = run.workspace
    assert (ws / "spec" / "changes" / "CR1-example.json").is_file()
    assert (ws / "visible_tests" / "cr2" / "test_cr2.py").is_file()
    assert "test_old_rule" not in (ws / "visible_tests" / "test_fake.py").read_text()
    assert git(ws, "status", "--porcelain") == ""
    log = git(ws, "log", "--format=%s").splitlines()
    assert "environment: change request 1" in log and "environment: change request 2" in log
    # Builder turns: write, stop (release) per stage. Step 5 adds one verifier call per stage.
    turns = [2, 4] if step < 5 else [3, 6]
    assert summary["releases"] == [{"cr": 1, "turn": turns[0]}, {"cr": 2, "turn": turns[1]}]
    expected = {"change_requests": 2, "stage_released": 3, "stage_passed": 3}
    assert {k: summary[k] for k in expected} == expected
    tools = _rows(tmp_path / "logs" / "t" / "tools.jsonl")
    assert [r for r in tools if r["tool"] == "_release"] == [
        {"turn": turns[0], "tool": "_release", "cr": 1, "retired": 1},
        {"turn": turns[1], "tool": "_release", "cr": 2, "retired": 0},
    ]
    if step == 5:
        assert (summary["verifications"], summary["approvals"]) == (3, 3)
    if step in (3, 4, 5):  # written once at the start, never touched by a release
        assert json.loads((ws / "features.json").read_text()) == [
            {"id": "R1", "title": "Load", "passes": False}
        ]
    _assert_no_leak(ws, tmp_path / "repo")


def test_step1_failing_tests_after_a_release_end_the_run(tmp_path: Path) -> None:
    run, model, summary = _run_step(tmp_path, step1_naive.run_step, lazy=2)
    assert summary["stop_reason"] == "no_tool_calls"
    assert summary["turns"] == 3
    assert (summary["stage_released"], summary["stage_passed"]) == (2, 1)
    assert model.seen[-1][-1]["content"] == ARRIVAL_1


def test_step1_failing_first_stage_ends_without_a_release(tmp_path: Path) -> None:
    run, model, summary = _run_step(tmp_path, step1_naive.run_step, lazy=1)
    assert summary["stop_reason"] == "no_tool_calls"
    assert summary["turns"] == 1
    assert (summary["stage_released"], summary["stage_passed"], summary["releases"]) == (1, 0, [])
    tools = _rows(tmp_path / "logs" / "t" / "tools.jsonl")
    assert [r["tool"] for r in tools] == ["_visible_tests"]


@pytest.mark.parametrize("step", [2, 3, 4, 5])
def test_failing_tests_after_a_release_get_the_fail_message(tmp_path: Path, step: int) -> None:
    run, model, summary = _run_step(tmp_path, ALL_STEPS[step], lazy=2)
    assert summary["stop_reason"] == DONE[step]
    first_after = 3 if step < 5 else 4  # the builder's call right after its early stop
    assert model.seen[first_after - 1][-1]["content"] == ARRIVAL_1
    assert model.seen[first_after][-1]["content"].startswith(
        "You stopped, but the visible tests fail: 1 failed, 2 passed. Continue."
    )
    assert (summary["stage_released"], summary["stage_passed"]) == (3, 3)
    if step == 5:
        assert (summary["verifications"], summary["approvals"]) == (3, 3)


def test_unstaged_repo_adds_nothing_to_step1(tmp_path: Path) -> None:
    model = ScriptedModel(dry_run_script)
    run = _prepare(tmp_path, model, crs=0)
    summary = step1_naive.run_step(run)
    assert (summary["stop_reason"], summary["turns"]) == ("no_tool_calls", 3)
    tools = [r["tool"] for r in _rows(tmp_path / "logs" / "t" / "tools.jsonl")]
    assert tools == ["write_file", "_commit", "run_shell"]
    expected = {"change_requests": 0, "stage_released": 1, "stage_passed": 0, "releases": []}
    assert {k: summary[k] for k in expected} == expected


def test_dry_run_script_on_a_staged_repo_still_ends_in_three_turns(tmp_path: Path) -> None:
    model = ScriptedModel(dry_run_script)
    summary = step1_naive.run_step(_prepare(tmp_path, model))
    assert (summary["stop_reason"], summary["turns"]) == ("no_tool_calls", 3)
    assert summary["releases"] == []


# --- no visible tests (task.visible_tests false) --------------------------------------------

NO_TESTS_ARRIVALS = [
    "Change request 1 has arrived: spec/changes/CR1.md.",
    "Change request 2 has arrived: spec/changes/CR2.md.",
]


def test_no_tests_workspace_has_spec_only(tmp_path: Path) -> None:
    repo = _fake_repo(tmp_path / "repo")
    ws = tmp_path / "ws"
    create_workspace(repo, ws, visible_tests=False)
    assert set(_files(ws)) == {".gitignore", "pytest.ini", "spec/CITY.md"}
    (ws / "visible_tests").mkdir()
    (ws / "visible_tests" / "conftest.py").write_text("")
    with pytest.raises(AssertionError, match="visible_tests in a no-tests workspace"):
        assert_isolated(ws, visible_tests=False)


def test_step1_no_tests_releases_on_every_stop_then_ends_unverified(tmp_path: Path) -> None:
    model = ScriptedModel(lambda turn: _done())  # stops at once, every time
    run = _prepare(tmp_path, model, visible_tests=False)
    summary = step1_naive.run_step(run)
    assert summary["stop_reason"] == "done_unverified"
    assert summary["turns"] == 3
    assert summary["releases"] == [{"cr": 1, "turn": 1}, {"cr": 2, "turn": 2}]
    expected = {"visible_tests": False, "stage_released": 3, "stage_passed": 0}
    assert {k: summary[k] for k in expected} == expected
    system, first, *rest = model.seen[-1]
    assert system["content"] == step1_naive.SYSTEM_PROMPT_NO_TESTS_STAGED
    assert first["content"] == step1_naive.FIRST_MESSAGE_NO_TESTS
    assert "test" not in (system["content"] + first["content"]).lower()
    users = [m["content"] for m in rest if m["role"] == "user"]
    assert users == NO_TESTS_ARRIVALS
    tools = [r["tool"] for r in _rows(tmp_path / "logs" / "t" / "tools.jsonl")]
    assert tools == ["_release", "_release"]  # no _visible_tests run
    ws = run.workspace
    assert (ws / "spec" / "changes" / "CR1-example.json").is_file()
    assert not (ws / "visible_tests").exists()
    assert_isolated(ws, released=2, visible_tests=False)
    _assert_no_leak(ws, tmp_path / "repo")
    summary_file = json.loads((tmp_path / "logs" / "t" / "summary.json").read_text())
    assert summary_file["visible_tests"] is False


def test_step1_no_tests_unstaged_stop_ends_unverified(tmp_path: Path) -> None:
    model = ScriptedModel(dry_run_script)
    summary = step1_naive.run_step(_prepare(tmp_path, model, crs=0, visible_tests=False))
    assert (summary["stop_reason"], summary["turns"]) == ("done_unverified", 3)
    assert model.seen[-1][0]["content"] == step1_naive.SYSTEM_PROMPT_NO_TESTS


@pytest.mark.parametrize("step", [2, 3, 4, 5, 6])
def test_steps_2_to_6_refuse_a_task_without_visible_tests(tmp_path: Path, step: int) -> None:
    run_step = {**ALL_STEPS, 6: step6_orchestrator.run_step}[step]
    run = _prepare(tmp_path, ScriptedModel(lambda turn: _done()), visible_tests=False)
    message = f"step {step} needs visible tests; not built for task.visible_tests false yet"
    with pytest.raises(ValueError, match=re.escape(message)):
        run_step(run)


def test_cli_refuses_before_making_a_workspace(tmp_path: Path) -> None:
    config = tmp_path / "step2.yaml"
    config.write_text(
        "step: step2_keep_going\ntask:\n  visible_tests: false\n"
        "model: {id: fake/scripted, provider_order: [none]}\n"
    )
    argv = ["run", "--config", str(config), "--name", "x", "--dry-run"]
    argv += ["--runs-dir", str(tmp_path / "logs"), "--workspace-root", str(tmp_path / "ws")]
    with pytest.raises(ValueError, match="step 2 needs visible tests"):
        main(argv)
    assert not (tmp_path / "logs").exists() and not (tmp_path / "ws").exists()


# --- the real repo --------------------------------------------------------------------------

CITY_IMPORT = re.compile(r"^\s*(?:from\s+city(\.\w+)*\s+import\s+(.+)|import\s+city\b.*)$", re.M)


def _release_sources(repo: Path) -> list[Path]:
    """Every file stages.release could copy from the repo."""
    sources: list[Path] = []
    for k in range(1, stages.change_requests(repo) + 1):
        sources += stages.ticket_files(repo, k)
        tests = repo / stages.STAGES / f"cr{k}" / stages.VISIBLE
        sources += [p for p in tests.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    return sources


def test_real_repo_release_sources_hold_nothing_hidden() -> None:
    sources = _release_sources(REPO_ROOT)
    if not sources:
        pytest.skip("the real repo has no change requests yet")
    for path in sources:
        rel = path.relative_to(REPO_ROOT)
        assert rel.parts[:2] == ("spec", "changes") or (
            rel.parts[0] == stages.STAGES and rel.parts[2] == stages.VISIBLE
        ), rel
        if path.suffix not in (".py", ".md", ".json", ".txt", ".csv"):
            continue
        text = path.read_text(encoding="utf-8")
        assert "hidden_tests" not in text and "scenario_kit" not in text, rel
        for match in CITY_IMPORT.finditer(text):
            assert match.group(2) is not None and match.group(1) is None, (rel, match.group(0))
            assert match.group(2).strip() == "City", (rel, match.group(0))
