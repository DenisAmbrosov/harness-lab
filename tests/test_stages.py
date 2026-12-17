"""The staged task holds together: for every change request the tests prove what they claim,
on the reference engine at the stage before and at the stage after (tools/stage_check.py)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import stage_check as stage_tools  # noqa: E402
import tiny_expected  # noqa: E402

from harness.core import stages  # noqa: E402

CRS = range(1, stages.change_requests(ROOT) + 1)
LATEST = 6


def test_there_are_five_change_requests() -> None:
    assert list(CRS) == [1, 2, 3, 4, 5]
    assert len(CRS) + 1 == LATEST


@pytest.mark.parametrize("cr", CRS)
def test_visible_suite_passes_at_its_stage_and_new_tests_fail_before(cr: int) -> None:
    after = stage_tools.visible(cr + 1)
    assert [n for n, outcome in after.items() if outcome != "passed"] == []
    new = [n for n in after if stage_tools.is_new(n, cr)]
    assert len(new) >= 10, "a change request brings its own visible tests"
    before = stage_tools.visible(cr + 1, engine_stage=cr)
    assert [n for n in new if before.get(n) == "passed"] == [], "passes without the change"


@pytest.mark.parametrize("cr", CRS)
def test_retired_lists_are_current(cr: int) -> None:
    # A retired test fails once the change request applies; nothing else is retired.
    listed = stages.retired_tests(ROOT, cr)
    lines = sorted(f"{file}::{name}" for file, names in listed.items() for name in names)
    assert lines == stage_tools.retired_lines(cr), "run `uv run python tools/stage_check.py retire`"


def test_every_held_out_scenario_of_a_change_request_fails_one_stage_earlier() -> None:
    assert stage_tools.hidden_unproven() == []


def test_hidden_suite_of_every_later_stage_passes_on_the_reference() -> None:
    # Stage 1 runs in this pytest session. Stages 2 to 6 run side by side, each in its own
    # process: main map day by day, invariants, determinism, resume, every scenario.
    runs = {}
    for stage in range(2, LATEST + 1):
        env = dict(os.environ, CITY_STAGE=str(stage))
        command = [sys.executable, "-m", "pytest", "hidden_tests", "-q", "-p", "no:cacheprovider"]
        runs[stage] = subprocess.Popen(
            command, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
    for stage, process in runs.items():
        output, _ = process.communicate(timeout=1200)
        assert process.returncode == 0, f"stage {stage}:\n{output[-1500:]}"
        assert " passed" in output and " failed" not in output


def test_each_later_stage_has_more_held_out_scenarios_and_keeps_the_old_ones() -> None:
    sys.path.insert(0, str(ROOT / "hidden_tests"))
    import json

    from stage import fixtures_dir

    ids = [
        set(json.loads((fixtures_dir(stage) / "scenarios.json").read_text()))
        for stage in range(1, LATEST + 1)
    ]
    for stage in range(2, LATEST + 1):
        earlier, now = ids[stage - 2], ids[stage - 1]
        assert len(now - earlier) >= 20, f"stage {stage} adds its own scenarios"
        assert len(earlier - now) <= 5, f"stage {stage} keeps the earlier scenarios"


def test_worked_examples_are_current() -> None:
    changes = ROOT / "spec" / "changes"
    assert (ROOT / "spec/examples/tiny/expected.json").read_text() == tiny_expected.render()
    for cr in range(1, 5):
        want = tiny_expected.render(stage=cr + 1, days=tiny_expected.CR_DAYS)
        assert (changes / f"CR{cr}-expected.json").read_text() == want, f"CR{cr}-expected.json"


# --- The real task end to end: the harness, the real tickets, an agent that gets it right ---

PINNED_ENGINE = """
# The reference engine fixed at stage {stage}: what a correct agent has built by that stage.
import importlib.util, sys
_spec = importlib.util.spec_from_file_location(
    "refcity", r"{init}", submodule_search_locations=[r"{package}"]
)
_module = importlib.util.module_from_spec(_spec)
sys.modules["refcity"] = _module
_spec.loader.exec_module(_module)


class City(_module.City):
    @classmethod
    def from_files(cls, map_path, citizens_path, seed):
        return super().from_files(map_path, citizens_path, seed, stage={stage})

    @classmethod
    def load(cls, path):
        return super().load(path, stage={stage})
"""


def _staged_run(tmp_path: Path, keeps_up: bool):  # type: ignore[no-untyped-def]
    """Step 2 on the real repo with a scripted agent. Whenever its engine is behind the stage
    of the workspace it writes the right one (only once if not `keeps_up`), then it stops."""
    from harness.cli import prepare_run
    from harness.core.config import Prices, parse_config
    from harness.core.model import ScriptedModel, tool_call
    from harness.core.tools import Tools
    from harness.steps import step2_keep_going

    package = ROOT / "reference" / "city"
    built = {"stage": 0}

    def script(turn: int) -> dict:  # type: ignore[type-arg]
        behind = built["stage"] < run.stage
        if behind and (keeps_up or built["stage"] == 0):
            built["stage"] = run.stage
            engine = PINNED_ENGINE.format(
                stage=run.stage, init=package / "__init__.py", package=package
            )
            call = tool_call(f"c{turn}", "write_file", path="city/__init__.py", content=engine)
            return {"role": "assistant", "content": "", "tool_calls": [call]}
        return {"role": "assistant", "content": "Done."}

    config = parse_config(
        {
            "step": "step2_keep_going",
            "model": {"id": "fake/scripted", "provider_order": ["none"]},
            "shell": {"python_venv": False, "sandbox": False},
            "caps": {"max_turns": 16},
        }
    )
    model = ScriptedModel(script)
    run = prepare_run(
        config,
        "e2e",
        model,
        Prices(0.0, 0.0, 0.0),
        tmp_path / "logs",
        workspace_root=tmp_path / "ws",
    )
    run.tools = Tools(run.workspace, config.shell, venv_bin=Path(sys.executable).parent)
    return run, model, step2_keep_going.run_step(run)


def test_a_correct_agent_walks_through_all_five_change_requests(tmp_path: Path) -> None:
    run, model, summary = _staged_run(tmp_path, keeps_up=True)
    assert summary["stop_reason"] == "done_tests_pass"
    assert (summary["stage_released"], summary["stage_passed"]) == (LATEST, LATEST)
    assert [r["cr"] for r in summary["releases"]] == [1, 2, 3, 4, 5]
    assert summary["turns"] == 12  # per stage: write the engine, stop
    arrivals = [m["content"] for m in model.seen[-1] if "has arrived" in str(m["content"])]
    assert len(arrivals) == 5
    assert arrivals[0].startswith(
        "Change request 1 has arrived: spec/changes/CR1.md. New visible tests: visible_tests/cr1/."
    )
    # The workspace now holds exactly the visible suite of the last stage, and the tickets.
    ws = run.workspace
    want = stages.visible_suite(ROOT, LATEST, tmp_path / "suite")
    for path in sorted(p for p in want.rglob("*.py")):
        assert (ws / "visible_tests" / path.relative_to(want)).read_text() == path.read_text()
    assert sorted(p.name for p in (ws / "spec" / "changes").glob("CR*.md")) == [
        f"CR{k}.md" for k in CRS
    ]
    for forbidden in ("hidden_tests", "reference", "stages", "crosscheck", "experiment"):
        assert not list(ws.rglob(forbidden)), forbidden


def test_an_agent_that_ignores_the_first_ticket_is_told_its_tests_fail(tmp_path: Path) -> None:
    run, model, summary = _staged_run(tmp_path, keeps_up=False)
    assert summary["stop_reason"] == "cap_turns"
    assert (summary["stage_released"], summary["stage_passed"]) == (2, 1)
    last = model.seen[-1][-1]["content"]
    assert last.startswith("You stopped, but the visible tests fail")
    assert "cr1/test_cr1.py" in last
