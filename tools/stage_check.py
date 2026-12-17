"""Check the staged task against the reference engine. Run from the repo root:

    uv run python tools/stage_check.py visible --stage 3  run the visible suite of stage 3
    uv run python tools/stage_check.py retire [--cr 2]    rewrite stages/cr<k>/retired.txt
    uv run python tools/stage_check.py prove              every CR's tests fail before, pass after
    uv run python tools/stage_check.py new --cr 2         CR2's visible tests with pytest's output
    uv run python tools/stage_check.py hidden [--cr 2]    held-out scenarios that prove nothing

Stage k+1 is stage 1 plus change requests 1..k (harness/core/stages.py). The reference engine
runs at a stage through CITY_STAGE (reference/city/stages.py).

retire: the visible tests of earlier stages that fail on the reference once the change request
applies encode a rule it replaced. They are listed in retired.txt and removed from a workspace
when the change request arrives. Run it for the change requests in order.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import score  # noqa: E402

from harness.core import stages  # noqa: E402

Outcomes = dict[str, str]  # pytest node id (relative to the suite) -> passed, failed, not run


def run_suite(suite: Path, engine_stage: int, work: Path) -> Outcomes:
    """Run a visible suite on the reference engine at one stage."""
    out = work / f"visible_{engine_stage}.jsonl"
    out.unlink(missing_ok=True)
    env = {
        "PYTHONPATH": os.pathsep.join([str(ROOT / "reference"), str(ROOT / "tools")]),
        "CITY_STAGE": str(engine_stage),
    }
    done = score.run_pytest(suite, env, out)
    results = {r["nodeid"]: r["outcome"] for r in score.read_lines(out) if "nodeid" in r}
    if not results:
        raise SystemExit(f"no tests ran in {suite}:\n{(done.stdout + done.stderr)[-2000:]}")
    return results


def is_new(nodeid: str, cr: int) -> bool:
    return nodeid.startswith(f"cr{cr}/")


def function_of(nodeid: str) -> tuple[str, str]:
    file, _, name = nodeid.partition("::")
    return file, name.split("[", 1)[0]


def build_suite(stage: int, tmp: Path) -> Path:
    """The visible suite of a stage in tmp/visible_tests, next to a link to spec/ (the tests
    read worked examples from ../spec, as in a workspace)."""
    (tmp / "spec").symlink_to(ROOT / "spec")
    return stages.visible_suite(ROOT, stage, tmp / "visible_tests")


def visible(stage: int, engine_stage: int | None = None) -> Outcomes:
    with tempfile.TemporaryDirectory() as tmp:
        suite = build_suite(stage, Path(tmp))
        return run_suite(suite, engine_stage or stage, Path(tmp))


def show_new(cr: int) -> int:
    """Run the new visible tests of one change request with pytest's own output: at its stage
    (all must pass), then at the stage before (all must fail)."""
    with tempfile.TemporaryDirectory() as tmp:
        suite = build_suite(cr + 1, Path(tmp))
        (Path(tmp) / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        codes = []
        for engine_stage, flags in ((cr + 1, ["--tb=short"]), (cr, ["--tb=no", "-rp"])):
            env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
            env.update(PYTHONPATH=str(ROOT / "reference"), CITY_STAGE=str(engine_stage))
            print(f"--- CR{cr} visible tests, reference at stage {engine_stage} ---", flush=True)
            command = [sys.executable, "-m", "pytest", str(suite / f"cr{cr}"), "-q", *flags]
            command += ["-p", "no:cacheprovider", "-c", str(Path(tmp) / "pytest.ini")]
            codes.append(subprocess.run(command, cwd=tmp, env=env).returncode)
    print("Wanted: everything passes at the first run, nothing passes at the second.")
    return codes[0]


def hidden_unproven(cr: int | None = None) -> list[str]:
    """Held-out scenarios of a change request that give the same values on the reference one
    stage earlier, so they would not notice a missing change. Empty when all is well."""
    sys.path.insert(0, str(ROOT / "hidden_tests"))
    from generate_fixtures import StagedCity
    from scenario_kit import run_scenario, select, v1_save_text
    from scenarios import all_scenarios
    from stage import SAVE_V2, fixtures_dir

    unproven = []
    for sc in all_scenarios():
        if sc.stage == 1 or (cr is not None and sc.stage != cr + 1):
            continue
        expected = json.loads((fixtures_dir(sc.stage) / "scenarios.json").read_text())[sc.id]
        before = StagedCity(sc.stage - 1)
        with tempfile.TemporaryDirectory() as tmp:
            try:
                v1_text = v1_save_text(before, sc, Path(tmp)) if sc.mode == "v1" else None
                save_format = 2 if sc.stage - 1 >= SAVE_V2 else 1
                run = run_scenario(before, sc, Path(tmp), v1_text, save_format)
                # Through JSON, as the stored expected values went.
                got = json.loads(json.dumps({sel: select(run, sel) for sel in expected}))
            except Exception:
                continue  # the earlier stage cannot even run it: proven
        if got == expected:
            unproven.append(sc.id)
    return unproven


def retired_lines(cr: int) -> list[str]:
    """The visible tests change request `cr` retires, as "file.py::test_name" lines."""
    with tempfile.TemporaryDirectory() as tmp:
        suite = build_suite(cr, Path(tmp))  # the suite before this change request
        overlay = ROOT / stages.STAGES / f"cr{cr}" / stages.VISIBLE
        shutil.copytree(overlay, suite, dirs_exist_ok=True)  # its files, nothing removed yet
        outcomes = run_suite(suite, cr + 1, Path(tmp))
    failed = sorted(n for n, o in outcomes.items() if o != "passed")
    own = [n for n in failed if is_new(n, cr)]
    if own:
        raise SystemExit(f"CR{cr}: its own visible tests fail at stage {cr + 1}: {own}")
    return sorted({"::".join(function_of(n)) for n in failed})


def retire(cr: int) -> list[str]:
    """Write stages/cr<cr>/retired.txt. Returns its lines."""
    lines = retired_lines(cr)
    header = (
        f"# Visible tests removed when change request {cr} arrives: they check a rule it"
        " replaces.\n# Written by `uv run python tools/stage_check.py retire`."
        " Do not edit by hand.\n"
    )
    path = ROOT / stages.STAGES / f"cr{cr}" / "retired.txt"
    path.write_text(header + "".join(line + "\n" for line in lines), encoding="utf-8")
    return lines


def prove() -> bool:
    """For every change request: at its stage the whole visible suite passes, and at the stage
    before every one of its new tests fails."""
    ok = True
    for cr in range(1, stages.change_requests(ROOT) + 1):
        after = visible(cr + 1)
        before = visible(cr + 1, engine_stage=cr)
        new = [n for n in after if is_new(n, cr)]
        failing_after = [n for n, o in after.items() if o != "passed"]
        passing_before = [n for n in new if before.get(n) == "passed"]
        print(
            f"CR{cr}: stage {cr + 1} suite {len(after)} tests, {len(failing_after)} fail;"
            f" {len(new)} new tests, {len(passing_before)} already pass at stage {cr}"
        )
        for nodeid in failing_after:
            print(f"  fails at stage {cr + 1}: {nodeid}")
        for nodeid in passing_before:
            print(f"  passes before the change: {nodeid}")
        ok = ok and bool(new) and not failing_after and not passing_before
    return ok


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    vis = sub.add_parser("visible", help="run a stage's visible suite on the reference")
    vis.add_argument("--stage", type=int, required=True)
    vis.add_argument("--engine-stage", type=int, help="reference stage (default: --stage)")
    ret = sub.add_parser("retire", help="rewrite retired.txt")
    ret.add_argument("--cr", type=int, help="one change request (default: all, in order)")
    sub.add_parser("prove", help="new tests fail before their change request and pass after")
    new = sub.add_parser("new", help="one change request's visible tests, pytest output")
    new.add_argument("--cr", type=int, required=True)
    hid = sub.add_parser("hidden", help="held-out scenarios that pass one stage earlier")
    hid.add_argument("--cr", type=int)
    args = parser.parse_args()
    if args.command == "visible":
        outcomes = visible(args.stage, args.engine_stage)
        bad = {n: o for n, o in outcomes.items() if o != "passed"}
        for nodeid, outcome in sorted(bad.items()):
            print(f"{outcome}: {nodeid}")
        print(f"{len(outcomes) - len(bad)} passed, {len(bad)} not")
        raise SystemExit(1 if bad else 0)
    if args.command == "retire":
        total = stages.change_requests(ROOT)
        for cr in [args.cr] if args.cr else range(1, total + 1):
            print(f"CR{cr}: {len(retire(cr))} tests retired")
    if args.command == "prove":
        raise SystemExit(0 if prove() else 1)
    if args.command == "new":
        raise SystemExit(show_new(args.cr))
    if args.command == "hidden":
        unproven = hidden_unproven(args.cr)
        for sid in unproven:
            print(f"same values one stage earlier: {sid}")
        print(f"{len(unproven)} held-out scenarios prove nothing")
        raise SystemExit(1 if unproven else 0)


if __name__ == "__main__":
    main()
