"""tools/compare_runs.py: what the agent wrote, and a row of the comparison table."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import compare_runs  # noqa: E402


def call(tool: str, **args: str) -> dict[str, str]:
    return {"tool": tool, "args": json.dumps(args)}


def test_written_paths_from_each_kind_of_tool_call() -> None:
    assert compare_runs.written_paths(call("write_file", path="./PROGRESS.md")) == ["PROGRESS.md"]
    shell = "cat > tests/test_a.py <<'EOF'\nx\nEOF\necho done >> PROGRESS.md 2>/dev/null"
    assert compare_runs.written_paths(call("run_shell", command=shell)) == [
        "tests/test_a.py",
        "PROGRESS.md",
    ]
    script = "python - <<'EOF'\nopen('check_test.py', 'w').write('x')\nEOF"
    assert compare_runs.written_paths(call("run_shell", command=script)) == ["check_test.py"]
    reads = "cat PROGRESS.md; python -m pytest -q 2>&1 | tail -n 3"
    assert compare_runs.written_paths(call("run_shell", command=reads)) == []
    assert compare_runs.written_paths(call("read_file", path="PROGRESS.md")) == []


def _run_dir(tmp_path: Path) -> Path:
    run = tmp_path / "run40-step4-haiku"
    run.mkdir()
    summary = {
        "model": {"id": "anthropic/claude-haiku-5.5"},
        "step": "step4_context_reset",
        "turns": 120,
        "wall_time_s": 600.0,
        "cost_usd": 0.25,
        "prompt_tokens": 4_200_000,
        "cache_hit_rate": 0.9,
        "context_resets": 3,
        "cut_off_replies": 1,
        "visible_tests": False,
        "stage_released": 3,
        "change_requests": 5,
    }
    (run / "summary.json").write_text(json.dumps(summary))
    (run / "config.json").write_text(json.dumps({"context": {"max_tokens": 64000}}))
    score = {
        "stage": {"released": 3, "last": 6},
        "held_out": {"all": {"rate": 0.8}},
        "held_out_by_stage": {"1": {"rate": 1.0}, "2": {"rate": 0.5}, "3": {"rate": 0.7}},
    }
    (run / "score.json").write_text(json.dumps(score))
    (run / "score_generic.json").write_text(json.dumps({"passed": 20, "total": 25}))
    (run / "score_acceptance.json").write_text(json.dumps({"passed": 10, "total": 30}))
    calls = [
        call("write_file", path="PROGRESS.md"),
        call("run_shell", command="echo x >> PROGRESS.md"),
        call("write_file", path="tests/test_city.py"),
        call("write_file", path="tests/test_city.py"),
        call("write_file", path="visible_tests/test_given.py"),
        {"tool": "_commit", "sha": "abc"},
    ]
    (run / "tools.jsonl").write_text("".join(json.dumps(c) + "\n" for c in calls))
    return run


def test_row_reads_every_file_of_a_run(tmp_path: Path) -> None:
    row = dict(zip(compare_runs.COLUMNS, compare_runs.row(_run_dir(tmp_path)) or [], strict=True))
    assert row["Setup"] == "64K, no visible tests"
    assert (row["Stages"], row["Held-out"], row["Regressions"]) == ("3/6", "80%", "s2 50%")
    assert (row["Wall min"], row["Cost $"], row["Prompt tokens"]) == ("10", "0.25", "4.2M")
    assert (row["PROGRESS.md writes"], row["Own test files"]) == ("2", "1")
    assert (row["Resets"], row["Verif. / approved"], row["Generic checks"]) == ("3", "", "20/25")
    assert row["Acceptance"] == "10/30"


def test_runs_in_picks_the_numbered_range(tmp_path: Path) -> None:
    for name in ("run14-a", "run15-b", "run33-c", "run34-d", "smoke20-e"):
        (tmp_path / name).mkdir()
    assert [p.name for p in compare_runs.runs_in(tmp_path, 15, 33)] == ["run15-b", "run33-c"]
