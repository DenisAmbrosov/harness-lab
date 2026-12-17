"""The vague task (task.mode vague): a one-paragraph brief and the interface, nothing else.

The workspace must hold no rule, constant, worked example, expected value, change request or
test of the exact task. These tests build it from the real repo and look for each kind of leak.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

from harness.cli import main, prepare_run
from harness.core.config import Prices, load_config, parse_config
from harness.core.model import ScriptedModel
from harness.core.workspace import assert_isolated, create_workspace
from harness.steps import step1_naive

REPO_ROOT = Path(__file__).parents[1]
VAGUE = REPO_ROOT / "spec_vague"
CONFIGS = REPO_ROOT / "harness" / "configs" / "vague"
ZERO = Prices(0.0, 0.0, 0.0)
WORKSPACE_FILES = {
    ".gitignore",
    "pytest.ini",
    "BRIEF.md",
    "spec_vague/INTERFACE.md",
    "spec_vague/maps/main/map.json",
    "spec_vague/maps/main/citizens.json",
}
# Numbers the interface needs: hunger runs 0 to 100, a road's condition 1 to 1000.
ALLOWED_NUMBERS = {"100", "1000"}


def _files(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and ".git" not in p.relative_to(root).parts
    }


def _workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    create_workspace(REPO_ROOT, ws, visible_tests=False, mode="vague")
    return ws


def _constants() -> dict[str, str]:
    """Every constant of the exact task (name: value), from the tables of CITY.md and the CRs."""
    found: dict[str, str] = {}
    spec = REPO_ROOT / "spec"
    row = re.compile(r"^\| `([A-Z][A-Z0-9_]+)` \| (-?\d+) \|", re.M)
    for doc in [spec / "CITY.md", *sorted(spec.glob("changes/*.md"))]:
        found.update(row.findall(doc.read_text()))
    return found


def test_workspace_holds_the_brief_the_interface_and_the_main_map_only(tmp_path: Path) -> None:
    assert set(_files(_workspace(tmp_path))) == WORKSPACE_FILES


def test_nothing_of_the_exact_task_leaks(tmp_path: Path) -> None:
    files = _files(_workspace(tmp_path))
    maps = {f"spec_vague/maps/main/{n}" for n in ("map.json", "citizens.json")}
    exact = {
        p.read_bytes()
        for folder in ("spec", "visible_tests", "hidden_tests", "stages", "reference")
        for p in (REPO_ROOT / folder).rglob("*")
        if p.is_file() and "maps" not in p.parts and "__pycache__" not in p.parts
    }
    for rel, data in files.items():
        if rel not in maps:
            assert data not in exact, f"{rel} is a file of the exact task"
    text = (files["BRIEF.md"] + files["spec_vague/INTERFACE.md"]).decode()
    constants = _constants()
    assert len(constants) > 40  # the tables were read
    named = [name for name in constants if name in text]
    assert not named, f"constants named: {named}"
    rule_ids = re.findall(r"\b[RGI]\d+\b|\bCR\d\b", text)
    assert not rule_ids, f"rule ids: {rule_ids}"
    numbers = set(re.findall(r"\b\d{2,}\b", text.replace("Python 3.11", ""))) - ALLOWED_NUMBERS
    assert not numbers, f"numbers beyond the interface: {numbers}"
    for word in ("expected", "hash", "ledger", "worked example", "test", "invariant"):
        assert word not in text.lower(), word


def test_main_map_is_the_exact_tasks_main_map() -> None:
    for name in ("map.json", "citizens.json"):
        got = (VAGUE / "maps" / "main" / name).read_bytes()
        assert got == (REPO_ROOT / "spec" / "maps" / "main" / name).read_bytes(), name


def test_brief_is_one_paragraph_of_120_to_180_words() -> None:
    title, *paragraphs = [p for p in (VAGUE / "BRIEF.md").read_text().split("\n\n") if p.strip()]
    assert title == "# Brief" and len(paragraphs) == 1
    assert 120 <= len(paragraphs[0].split()) <= 180
    assert "Money must never appear from nowhere or disappear." in paragraphs[0]
    assert "—" not in paragraphs[0]


def test_isolation_check_refuses_spec_or_visible_tests_in_a_vague_workspace(
    tmp_path: Path,
) -> None:
    ws = _workspace(tmp_path)
    assert_isolated(ws, fresh=True, visible_tests=False, mode="vague")
    for folder in ("spec", "visible_tests"):
        (ws / folder).mkdir()
        (ws / folder / "x.md").write_text("x")
        with pytest.raises(AssertionError, match=f"{folder} in a vague-task workspace"):
            assert_isolated(ws, visible_tests=False, mode="vague")
        (ws / folder / "x.md").unlink()
        (ws / folder).rmdir()


@pytest.mark.parametrize(
    ("task", "message"),
    [
        ({"mode": "vague"}, "task.mode vague has no visible tests"),
        ({"mode": "fuzzy", "visible_tests": False}, "task.mode must be one of"),
    ],
)
def test_config_refuses_a_bad_task(task: dict[str, Any], message: str) -> None:
    raw = {"model": {"id": "fake/scripted", "provider_order": ["none"]}, "task": task}
    with pytest.raises(ValueError, match=message):
        parse_config(raw)


def test_default_task_mode_is_unchanged() -> None:
    raw = {"model": {"id": "fake/scripted", "provider_order": ["none"]}}
    assert parse_config(raw).task.mode == "spec"


def test_step1_vague_has_no_change_requests_and_ends_unverified(tmp_path: Path) -> None:
    raw = {
        "model": {"id": "fake/scripted", "provider_order": ["none"]},
        "shell": {"python_venv": False, "sandbox": False},
        "task": {"mode": "vague", "visible_tests": False},
    }
    model = ScriptedModel(lambda turn: {"role": "assistant", "content": "Done."})
    run = prepare_run(
        parse_config(raw), "t", model, ZERO, tmp_path / "logs", workspace_root=tmp_path / "ws"
    )
    summary = step1_naive.run_step(run)
    assert (summary["stop_reason"], summary["turns"]) == ("done_unverified", 1)
    expected = {"task_mode": "vague", "change_requests": 0, "stage_released": 1, "releases": []}
    assert {k: summary[k] for k in expected} == expected
    system, first = model.seen[-1]
    assert system["content"] == (
        "Build what BRIEF.md describes, following the interface in spec_vague/."
    )
    assert first["content"] == step1_naive.FIRST_MESSAGE_NO_TESTS
    assert "test" not in (system["content"] + first["content"]).lower()
    assert not (tmp_path / "logs" / "t" / "tools.jsonl").exists()  # no release, no test run
    assert set(_files(run.workspace)) == WORKSPACE_FILES


@pytest.mark.parametrize(
    "name", ["step1-vague-haiku-5.5.yaml", "smoke/smoke-step1-vague-haiku-5.5.yaml"]
)
def test_vague_configs(name: str) -> None:
    config = load_config(CONFIGS / name)
    assert (config.step, config.task.mode, config.task.visible_tests) == (
        "step1_naive",
        "vague",
        False,
    )
    caps = (config.caps.max_spend_usd, config.caps.max_turns, config.caps.max_wall_minutes)
    assert caps == ((0.10, 30, 15.0) if name.startswith("smoke/") else (3.0, 400, 120.0))
    assert config.model.id == "anthropic/claude-haiku-5.5"


@pytest.mark.skipif(sys.platform != "darwin", reason="the configs use the macOS sandbox")
def test_dry_run_of_the_vague_config_completes(tmp_path: Path) -> None:
    config = CONFIGS / "smoke" / "smoke-step1-vague-haiku-5.5.yaml"
    argv = ["run", "--config", str(config), "--name", "dry", "--dry-run"]
    argv += ["--runs-dir", str(tmp_path / "logs"), "--workspace-root", str(tmp_path / "ws")]
    assert main(argv) == 0
    summary = json.loads((tmp_path / "logs" / "dry" / "summary.json").read_text())
    # The dry-run script: write a file, run a shell command, stop. One build, no stages.
    assert (summary["stop_reason"], summary["turns"]) == ("done_unverified", 3)
    assert (summary["task_mode"], summary["change_requests"], summary["stage_released"]) == (
        "vague",
        0,
        1,
    )
    ws = tmp_path / "ws" / "dry" / "workspace"
    assert set(_files(ws)) == WORKSPACE_FILES | {"hello.py"}
