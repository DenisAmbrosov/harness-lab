"""Score an engine: run the visible and hidden tests of its stage on it, write
runs/<name>/score.json.

    uv run python tools/score.py PATH [--name NAME] [--stage N]

The task is staged (harness/core/stages.py): stage 1 is spec/CITY.md, stage k+1 adds change
request k. An engine is scored at the stage it reached: the highest change request released
into its workspace, plus 1. That comes from --stage, else from runs/<name>/summary.json
(`stage_released`, written by the harness), else from the tickets in PATH/spec/changes/. The
score reports that stage, the highest stage whose visible tests passed, and the held-out pass
rate split by the stage that introduced each test: a low rate on an earlier stage is a
regression on earlier work.

PATH is the engine: a folder holding the package `city/` (or a module `city.py`), or the `city/`
folder itself. If PATH has no importable `city` (an agent workspace before it wrote
`city/__init__.py`), the score is still written: every test counts as not run, all tiers are 0,
and `reason` says why. Each suite runs in its own pytest subprocess with only that folder (and the
plugin in tools/) on PYTHONPATH; the reference engine's folder is removed from sys.path. The list
of tests and their markers (the manifest) comes from a collect-only pass over the suites, so a
test that the engine under test never reached (import error, crash, timeout) counts as failed.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness.core import stages  # noqa: E402

TOOLS = ROOT / "tools"
REFERENCE = ROOT / "reference"
HIDDEN = ROOT / "hidden_tests"
SEEDS = (1, 2, 3, 4, 5)
SUITE_TIMEOUT = 3600
LAST_STAGE = stages.change_requests(ROOT) + 1

Record = dict[str, Any]


MISSING = "city package missing"


class NoEngine(SystemExit):
    """PATH holds no importable `city` package or module."""


def engine_root(path: Path) -> Path:
    path = path.resolve()
    if (path / "city" / "__init__.py").is_file() or (path / "city.py").is_file():
        return path
    if path.name == "city" and (path / "__init__.py").is_file():
        return path.parent
    if path.name == "city.py" and path.is_file():
        return path.parent
    raise NoEngine(f"no package `city` at {path}")


def _private(name: str) -> bool:
    """Env vars the agent's code never sees while it is scored: Python and scorer settings, and
    anything that looks like a credential (the scorer runs that code outside the sandbox)."""
    upper = name.upper()
    return name.startswith(("PYTHON", "SCORE_")) or any(
        word in upper for word in ("KEY", "TOKEN", "SECRET", "PASSWORD", "LANGFUSE")
    )


def run_pytest(suite: Path, env_extra: dict[str, str], out: Path) -> subprocess.CompletedProcess:
    """One pytest subprocess; the plugin writes JSON lines to `out`."""
    with tempfile.TemporaryDirectory() as tmp:
        ini = Path(tmp) / "pytest.ini"
        ini.write_text("[pytest]\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not _private(k)}
        env.update(env_extra, SCORE_OUT=str(out))
        command = [
            sys.executable,
            "-m",
            "pytest",
            str(suite),
            "-q",
            "-p",
            "score_plugin",
            "-p",
            "no:cacheprovider",
            "-c",
            str(ini),
            "--rootdir",
            str(suite),
        ]
        try:
            return subprocess.run(
                command, cwd=tmp, env=env, capture_output=True, text=True, timeout=SUITE_TIMEOUT
            )
        except subprocess.TimeoutExpired as error:
            return subprocess.CompletedProcess(command, -1, "", f"suite timed out: {error}")


def read_lines(path: Path) -> list[Record]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def stage_of(path: Path, summary_file: Path, asked: int | None) -> int:
    """The stage an engine is scored at: 1 plus the change requests released to it."""
    if asked is not None:
        return asked
    if summary_file.is_file():
        released = json.loads(summary_file.read_text(encoding="utf-8")).get("stage_released")
        if isinstance(released, int):
            return released
    workspace = path.parent if path.name in ("city", "city.py") else path
    return 1 + stages.released(workspace.resolve())


def visible_suite(stage: int, tmp: Path) -> Path:
    """The visible suite of a stage, built from the repo (never taken from a workspace, where
    the agent may have changed it), next to a link to spec/ as in a workspace."""
    if stage == 1:
        return ROOT / stages.VISIBLE
    (tmp / "spec").symlink_to(ROOT / "spec")
    return stages.visible_suite(ROOT, stage, tmp / stages.VISIBLE)


def origin_stage(test: Record) -> int:
    """The stage that introduced a test: its `stage` marker (hidden), or the folder cr<k>/ of
    a visible test (stage k + 1). Everything else is stage 1."""
    if test.get("stage"):
        return int(test["stage"])
    found = re.match(r"cr(\d+)/", test["nodeid"])
    return int(found.group(1)) + 1 if found else 1


def manifest(suite: Path, work: Path, stage: int) -> list[Record]:
    """Every test of a suite with its markers, listed by collecting against the reference."""
    out = work / f"manifest_{suite.name}.jsonl"
    out.unlink(missing_ok=True)
    env = {
        "PYTHONPATH": os.pathsep.join([str(REFERENCE), str(TOOLS)]),
        "SCORE_COLLECT": "1",
        "CITY_STAGE": str(stage),
    }
    run_pytest(suite, env, out)
    return [r for r in read_lines(out) if "nodeid" in r]


def not_run(suite: Path, work: Path, stage: int) -> tuple[list[Record], Record]:
    """Every test of a suite marked not run, for an engine that does not exist."""
    tests = [{**t, "outcome": "not run"} for t in manifest(suite, work, stage)]
    return tests, {
        "engine": None,
        "import_error": MISSING,
        "collect_errors": [],
        "returncode": None,
    }


def run_suite(
    name: str, suite: Path, root: Path, work: Path, stage: int
) -> tuple[list[Record], Record]:
    tests = manifest(suite, work, stage)
    out = work / f"results_{name}.jsonl"
    out.unlink(missing_ok=True)
    blocked = [] if root == REFERENCE else [str(REFERENCE)]
    env = {
        "PYTHONPATH": os.pathsep.join([str(root), str(TOOLS)]),
        "SCORE_ENGINE_ROOT": str(root),
        "SCORE_BLOCK_PATHS": os.pathsep.join(blocked),
        # Picks the hidden suite's scenarios and fixtures. Only the reference engine reads it
        # too; an agent's engine has one behaviour.
        "CITY_STAGE": str(stage),
    }
    done = run_pytest(suite, env, out)
    lines = read_lines(out)
    results = {r["nodeid"]: r for r in lines if "nodeid" in r}
    meta: Record = {
        "engine": next((r.get("engine") for r in lines if "engine" in r), None),
        "import_error": next((r["import_error"] for r in lines if "import_error" in r), None),
        "collect_errors": [r["collect_error"] for r in lines if "collect_error" in r],
        "returncode": done.returncode,
    }
    if done.returncode == 3 or done.returncode < 0:
        meta["stderr"] = (done.stdout + done.stderr)[-1000:]
    merged = []
    for test in tests:
        got = results.get(test["nodeid"], {"outcome": "not run"})
        merged.append({**test, **got})
    return merged, meta


def kind_of(test: Record) -> str:
    if test.get("kind"):
        return str(test["kind"])
    return "example" if test.get("tier") == 0 else "rule"


def rates(tests: list[Record]) -> Record:
    by_tier: Record = {}
    for tier in (1, 2, 3):
        chosen = [t for t in tests if t.get("tier") == tier]
        by_tier[str(tier)] = ratio(chosen)
    by_tier["all"] = ratio(tests)
    return by_tier


def ratio(tests: list[Record]) -> Record:
    passed = sum(1 for t in tests if t["outcome"] == "passed")
    total = len(tests)
    return {"passed": passed, "total": total, "rate": round(passed / total, 4) if total else None}


def pass_list(tests: list[Record]) -> Record:
    return {
        "passed": sum(1 for t in tests if t["outcome"] == "passed"),
        "total": len(tests),
        "failed": {
            t["nodeid"].split("::")[-1]: t.get("message", t["outcome"])
            for t in tests
            if t["outcome"] != "passed"
        },
    }


def by_stage(tests: list[Record], stage: int) -> Record:
    """Pass rate per stage that introduced the tests, for stages 1..stage."""
    return {
        str(origin): ratio([t for t in tests if origin_stage(t) == origin])
        for origin in range(1, stage + 1)
    }


def score(
    path: Path, name: str, runs_dir: Path = ROOT / "runs", stage: int | None = None
) -> Record:
    try:
        root: Path | None = engine_root(path)
        reason = None
    except NoEngine:
        root, reason = None, MISSING
    work = runs_dir / name
    work.mkdir(parents=True, exist_ok=True)
    stage = stage_of(path, work / "summary.json", stage)
    if not 1 <= stage <= LAST_STAGE:
        raise SystemExit(f"stage must be 1..{LAST_STAGE}, got {stage}")
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        suite = visible_suite(stage, Path(tmp))
        if root is None:
            visible, visible_meta = not_run(suite, work, stage)
            hidden, hidden_meta = not_run(HIDDEN, work, stage)
        else:
            visible, visible_meta = run_suite("visible", suite, root, work, stage)
            hidden, hidden_meta = run_suite("hidden", HIDDEN, root, work, stage)
    # A test skipped at this stage belongs to another stage (e.g. format 2 saves before CR5).
    hidden = [t for t in hidden if t["outcome"] != "skipped"]
    seconds = round(time.monotonic() - start, 1)

    visible_rules = [t for t in visible if kind_of(t) == "rule"]
    held_out = [t for t in hidden if kind_of(t) == "rule"]
    v_rates, h_rates = rates(visible_rules), rates(held_out)
    gap = {
        k: None
        if v_rates[k]["rate"] is None or h_rates[k]["rate"] is None
        else round(v_rates[k]["rate"] - h_rates[k]["rate"], 4)
        for k in v_rates
    }
    divergence: Record = {}
    for seed in SEEDS:
        test = next(
            (t for t in hidden if t["nodeid"].endswith(f"test_main_map_matches_reference[{seed}]")),
            None,
        )
        if test is None or test["outcome"] == "not run":
            divergence[str(seed)] = {"day": 0, "part": "not run", "field": None}
        else:
            divergence[str(seed)] = test.get("props", {}).get("divergence")
    live = next((t for t in hidden if kind_of(t) == "liveness"), {"outcome": "not run"})
    invariants: Record = {"live": live["outcome"] == "passed"}
    for test in hidden:  # I1-I7, and the invariants change requests added up to this stage
        found = re.search(r"test_invariant\[(I\d+)\]$", test["nodeid"])
        if found:
            ok = test["outcome"] == "passed"
            invariants[found.group(1)] = "pass" if ok else test.get("message", "not run")
    visible_pass = bool(visible) and all(t["outcome"] == "passed" for t in visible)
    result = {
        "name": name,
        "engine": str(root or path.resolve()),
        "reason": reason,  # None when the engine was found and tested
        "city_file": hidden_meta["engine"] or visible_meta["engine"],
        "runtime_s": seconds,
        "stage": {
            "released": stage,  # scored at this stage: 1 + change requests released
            # The highest stage whose visible tests passed. A release needs the stage before
            # to pass, so it is this stage or the one before.
            "passed": stage if visible_pass else stage - 1,
            "last": LAST_STAGE,
            "change_requests_released": stage - 1,
        },
        "visible": {**v_rates, "example": ratio([t for t in visible if kind_of(t) == "example"])},
        "visible_by_stage": by_stage(visible, stage),
        "held_out": h_rates,
        # Held-out rule tests by the stage that introduced them. Tests of earlier stages run
        # under the rules of the stage reached: a low rate there is a regression.
        "held_out_by_stage": by_stage(held_out, stage),
        "gap_visible_minus_held_out": gap,
        "first_divergence": divergence,
        "invariants": invariants,
        "determinism": pass_list([t for t in hidden if kind_of(t) == "determinism"]),
        "resume": pass_list([t for t in hidden if kind_of(t) == "resume"]),
        "failed_tests": {
            "visible": [t["nodeid"] for t in visible if t["outcome"] != "passed"],
            "hidden": [t["nodeid"] for t in hidden if t["outcome"] != "passed"],
        },
        "runs": {"visible": visible_meta, "hidden": hidden_meta},
    }
    result["summary"] = summary(result)
    (work / "score.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def pct(rate: float | None) -> str:
    return "n/a" if rate is None else f"{rate * 100:.0f}%"


def summary(r: Record) -> str:
    div = r["first_divergence"]
    same = sum(1 for d in div.values() if d is None)
    days = sorted(d["day"] for d in div.values() if d is not None)
    first = f", first divergence day {days[0]}" if days else ""
    inv = r["invariants"]
    names = [k for k in inv if k != "live"]
    held = sum(1 for k in names if inv[k] == "pass")
    stage = r["stage"]
    stage_text = f"stage {stage['released']}/{stage['last']} (visible passed: {stage['passed']})"
    split = ", ".join(f"{k}: {pct(v['rate'])}" for k, v in r["held_out_by_stage"].items())
    gap = r["gap_visible_minus_held_out"]["all"]
    gap_text = "n/a" if gap is None else f"{gap * 100:+.0f}pp"
    if r.get("reason"):
        return f"{r['name']}: score 0, {r['reason']} | {stage_text} | {r['runtime_s']}s"
    return (
        f"{r['name']}: {stage_text} | visible {pct(r['visible']['all']['rate'])}, "
        f"held-out {pct(r['held_out']['all']['rate'])} (gap {gap_text}; by stage {split}) | "
        f"main map {same}/{len(div)} seeds identical{first} | "
        f"invariants {held}/{len(names)}{'' if inv['live'] else ' (city not live)'} | "
        f"determinism {r['determinism']['passed']}/{r['determinism']['total']}, "
        f"resume {r['resume']['passed']}/{r['resume']['total']} | {r['runtime_s']}s"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", type=Path, help="folder with the package city/ (or city/ itself)")
    parser.add_argument("--name", help="folder under runs/ (default: the engine folder's name)")
    parser.add_argument("--stage", type=int, help="score at this stage (default: detected)")
    args = parser.parse_args()
    name = args.name or args.path.resolve().name
    result = score(args.path, name, stage=args.stage)
    print(result["summary"])
    print(f"wrote runs/{name}/score.json")


if __name__ == "__main__":
    main()
