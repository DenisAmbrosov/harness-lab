"""One comparison table of runs beyond pass/fail, in markdown.

    uv run python tools/compare_runs.py [--from 15] [--to 33] [--out experiment/steps/COMPARISON.md]

Reads runs/run<N>-*/ for N in the range: summary.json and config.json (the harness), score.json
(tools/score.py), score_generic.json (tools/score_generic.py) and score_acceptance.json
(tools/score_acceptance.py) when present, and tools.jsonl
for what the agent wrote. A row per run.

What the agent wrote is read from its tool calls, so it is approximate: a file counts as written
by `write_file` or `edit` with its path, or by a shell command that redirects into it (`>`,
`>>`, `tee`) or opens it for writing in Python (`open(path, "w")`). Files the harness writes
itself (step 3 seeds PROGRESS.md) do not count.

- PROGRESS.md writes: tool calls that write a file named PROGRESS.md.
- Own test files: distinct files named test_*.py or *_test.py the agent wrote, outside
  visible_tests/ (the suite we gave it).
- Regressions: stages before the one reached whose held-out rule tests are below 100%.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
RUN_NAME = re.compile(r"^run(\d+)-")
REDIRECT = re.compile(r"(?:>>?|\btee\s+(?:-a\s+)?)\s*([\"']?)([\w./-]+)\1")
PY_OPEN = re.compile(r"open\(\s*([\"'])([^\"']+)\1\s*,\s*[\"'][wax]")
TEST_FILE = re.compile(r"(^|/)(test_[^/]*\.py|[^/]*_test\.py)$")

Record = dict[str, Any]

COLUMNS = (
    "Run",
    "Model",
    "Step",
    "Setup",
    "Stages",
    "Held-out",
    "Turns",
    "Wall min",
    "Cost $",
    "Prompt tokens",
    "Cache hit",
    "Resets",
    "Verif. / approved",
    "Cut-offs",
    "PROGRESS.md writes",
    "Own test files",
    "Regressions",
    "Generic checks",
    "Acceptance",
)


def read_json(path: Path) -> Record | None:
    if not path.is_file():
        return None
    data: Record = json.loads(path.read_text(encoding="utf-8"))
    return data


def written_paths(entry: Record) -> list[str]:
    """Workspace paths one logged tool call wrote (approximate, see the module doc)."""
    try:
        args = json.loads(entry.get("args") or "{}")
    except json.JSONDecodeError:
        return []
    if not isinstance(args, dict):
        return []
    if entry.get("tool") in ("write_file", "edit"):
        path = args.get("path")
        return [normal(path)] if isinstance(path, str) and path else []
    if entry.get("tool") == "run_shell" and isinstance(args.get("command"), str):
        command = args["command"]
        found = [m.group(2) for m in REDIRECT.finditer(command)]
        found += [m.group(2) for m in PY_OPEN.finditer(command)]
        return [normal(p) for p in found if p not in ("/dev/null", "&1", "&2")]
    return []


def normal(path: str) -> str:
    path = path.strip()
    while path.startswith("./"):
        path = path[2:]
    return path


def agent_writes(tools_log: Path) -> tuple[int, int]:
    """(PROGRESS.md writes, distinct own test files) from a run's tools.jsonl."""
    progress, tests = 0, set()
    if not tools_log.is_file():
        return 0, 0
    for line in tools_log.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        paths = written_paths(entry)
        if any(Path(p).name == "PROGRESS.md" for p in paths):
            progress += 1
        tests |= {p for p in paths if TEST_FILE.search(p) and not p.startswith("visible_tests/")}
    return progress, len(tests)


def setup(summary: Record, config: Record | None) -> str:
    flags = []
    window = (config or {}).get("context", {}).get("max_tokens")
    if window:
        flags.append(f"{window // 1000}K")
    if summary.get("task_mode") == "vague":
        flags.append("vague brief")
    elif summary.get("visible_tests") is False:
        flags.append("no visible tests")
    return ", ".join(flags)


def pct(rate: float | None) -> str:
    return "n/a" if rate is None else f"{rate * 100:.0f}%"


def row(run_dir: Path) -> list[str] | None:
    summary = read_json(run_dir / "summary.json")
    if summary is None:
        return None
    config = read_json(run_dir / "config.json")
    score = read_json(run_dir / "score.json")
    generic = read_json(run_dir / "score_generic.json")
    acceptance = read_json(run_dir / "score_acceptance.json")
    progress, tests = agent_writes(run_dir / "tools.jsonl")
    if score:
        stage = score["stage"]
        stages = f"{stage['released']}/{stage['last']}"
        held = pct(score["held_out"]["all"]["rate"])
        earlier = {
            k: v for k, v in score["held_out_by_stage"].items() if int(k) < stage["released"]
        }
        low = [f"s{k} {pct(v['rate'])}" for k, v in earlier.items() if (v["rate"] or 0) < 1]
        regressions = ", ".join(low) if low else "none"
    else:
        stages = f"{summary.get('stage_released', 1)}/{summary.get('change_requests', 0) + 1}"
        held, regressions = "not scored", "not scored"
    verifications = summary.get("verifications")
    verified = (
        f"{verifications} / {summary.get('approvals', 0)}" if verifications is not None else ""
    )
    return [
        run_dir.name,
        str(summary["model"]["id"]).split("/")[-1],
        summary["step"].split("_")[0].removeprefix("step"),
        setup(summary, config),
        stages,
        held,
        str(summary["turns"]),
        f"{summary['wall_time_s'] / 60:.0f}",
        f"{summary['cost_usd']:.2f}",
        f"{summary['prompt_tokens'] / 1e6:.1f}M",
        pct(summary.get("cache_hit_rate")),
        str(summary.get("context_resets", "")),
        verified,
        str(summary.get("cut_off_replies", 0)),
        str(progress),
        str(tests),
        regressions,
        f"{generic['passed']}/{generic['total']}" if generic else "",
        f"{acceptance['passed']}/{acceptance['total']}" if acceptance else "",
    ]


def runs_in(runs_dir: Path, first: int, last: int) -> list[Path]:
    found = []
    for path in runs_dir.iterdir():
        match = RUN_NAME.match(path.name)
        if path.is_dir() and match and first <= int(match.group(1)) <= last:
            found.append((int(match.group(1)), path))
    return [path for _, path in sorted(found)]


def table(rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
    lines += ["| " + " | ".join(cells) + " |" for cells in rows]
    return "\n".join(lines) + "\n"


def document(rows: list[list[str]], first: int, last: int, command: str) -> str:
    return (
        f"# Comparison of runs {first}-{last}\n\n"
        f"Generated by `{command}`. Do not edit by hand: rerun it.\n\n"
        "Stages: the stage reached out of 6. Held-out: hidden rule tests at that stage. Setup:"
        " the context window and the task variant. Resets: context resets (step 4 on)."
        " Verif. / approved: verifier checks and approvals (step 5 on). Cut-offs: replies cut"
        " at the output limit. PROGRESS.md writes and own test files are read from the tool"
        " calls (approximate; see tools/compare_runs.py). Regressions: earlier stages below"
        " 100% held-out. Generic checks: tools/score_generic.py, when it was run."
        " Acceptance: the hidden acceptance checks of the vague brief"
        " (tools/score_acceptance.py), when they were run.\n\n" + table(rows)
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--from", dest="first", type=int, default=15)
    parser.add_argument("--to", dest="last", type=int, default=33)
    parser.add_argument("--runs-dir", type=Path, default=ROOT / "runs")
    parser.add_argument("--out", type=Path, help="write the markdown here (default: print)")
    args = parser.parse_args()
    rows = [r for r in map(row, runs_in(args.runs_dir, args.first, args.last)) if r]
    command = f"uv run python tools/compare_runs.py --from {args.first} --to {args.last}"
    text = document(rows, args.first, args.last, command)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"wrote {args.out} ({len(rows)} runs)")
    else:
        print(text)


if __name__ == "__main__":
    main()
