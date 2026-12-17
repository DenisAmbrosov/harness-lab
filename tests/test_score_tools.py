"""tools/score.py: finding the engine package and writing the one-line summary."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import score  # noqa: E402


def test_engine_root_accepts_the_folder_or_the_package() -> None:
    assert score.engine_root(ROOT / "reference") == ROOT / "reference"
    assert score.engine_root(ROOT / "reference" / "city") == ROOT / "reference"
    assert score.engine_root(ROOT / "crosscheck" / "engine_b") == ROOT / "crosscheck" / "engine_b"
    with pytest.raises(SystemExit):
        score.engine_root(ROOT / "spec")


def test_summary_names_the_first_divergence_and_dead_city() -> None:
    result = {
        "name": "x",
        "visible": {"all": {"rate": 1.0}},
        "held_out": {"all": {"rate": 0.5}},
        "gap_visible_minus_held_out": {"all": 0.5},
        "first_divergence": {"1": None, "2": {"day": 9, "part": "state", "field": "f"}},
        "invariants": {"live": False, **{f"I{i}": "fail" for i in range(1, 8)}},
        "stage": {"released": 3, "passed": 2, "last": 6},
        "held_out_by_stage": {"1": {"rate": 0.9}, "2": {"rate": 0.5}, "3": {"rate": 0.0}},
        "determinism": {"passed": 1, "total": 4},
        "resume": {"passed": 0, "total": 6},
        "runtime_s": 3.0,
    }
    line = score.summary(result)
    assert "stage 3/6 (visible passed: 2)" in line
    assert "held-out 50% (gap +50pp; by stage 1: 90%, 2: 50%, 3: 0%)" in line
    assert "1/2 seeds identical, first divergence day 9" in line
    assert "invariants 0/7 (city not live)" in line


def test_missing_city_package_scores_zero(tmp_path: Path) -> None:
    # An agent workspace that wrote city/ files but no __init__.py (smoke run S1, Dec 5).
    workspace = tmp_path / "workspace"
    (workspace / "city").mkdir(parents=True)
    (workspace / "city" / "constants.py").write_text("X = 1\n")
    result = score.score(workspace, "ws", runs_dir=tmp_path / "runs")
    written = json.loads((tmp_path / "runs" / "ws" / "score.json").read_text())
    assert written["reason"] == result["reason"] == "city package missing"
    for part in ("visible", "held_out"):
        for tier in ("1", "2", "3", "all"):
            assert written[part][tier]["passed"] == 0
            assert written[part][tier]["rate"] == 0.0
    assert written["visible"]["all"]["total"] > 0 and written["held_out"]["all"]["total"] > 0
    assert not any(v == "pass" for k, v in written["invariants"].items() if k != "live")
    assert written["summary"].startswith("ws: score 0, city package missing")


def test_stage_comes_from_the_flag_then_the_run_summary_then_the_tickets(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    (workspace / "spec" / "changes").mkdir(parents=True)
    for cr in (1, 2):
        (workspace / "spec" / "changes" / f"CR{cr}.md").write_text("ticket\n")
    summary = tmp_path / "summary.json"
    assert score.stage_of(workspace, summary, None) == 3  # two tickets reached the workspace
    assert score.stage_of(workspace / "city", summary, None) == 3
    summary.write_text(json.dumps({"stage_released": 2}))
    assert score.stage_of(workspace, summary, None) == 2  # the harness's own count wins
    assert score.stage_of(workspace, summary, 5) == 5
    assert score.stage_of(tmp_path / "nothing", tmp_path / "none.json", None) == 1


STUCK_ENGINE = """
# The reference engine fixed at stage {stage}, as an agent's engine that missed later tickets.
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


def test_an_engine_one_change_request_behind_shows_as_a_regression(tmp_path: Path) -> None:
    # Released: CR1 and CR2 (stage 3). The engine implements CR1 only (stage 2).
    package = ROOT / "reference" / "city"
    engine = tmp_path / "engine" / "city"
    engine.mkdir(parents=True)
    (engine / "__init__.py").write_text(
        STUCK_ENGINE.format(stage=2, init=package / "__init__.py", package=package)
    )
    result = score.score(tmp_path / "engine", "stuck", runs_dir=tmp_path / "runs", stage=3)
    assert result["stage"] == {
        "released": 3,
        "passed": 2,
        "last": 6,
        "change_requests_released": 2,
    }
    by_stage = result["held_out_by_stage"]
    assert sorted(by_stage) == ["1", "2", "3"]
    assert by_stage["3"]["rate"] == 0.0 and by_stage["3"]["total"] >= 20  # CR2's own tests
    # Earlier work under today's rules: what does not touch the bank still passes.
    assert 0.0 < by_stage["1"]["rate"] < 1.0
    assert result["visible_by_stage"]["3"]["passed"] == 0
    assert all(d is not None and d["day"] == 0 for d in result["first_divergence"].values())
    assert sorted(k for k in result["invariants"] if k != "live") == sorted(
        ["I1", "I2", "I3", "I4", "I5", "I6", "I7", "I10", "I11"]
    )
    assert "stage 3/6 (visible passed: 2)" in result["summary"]
