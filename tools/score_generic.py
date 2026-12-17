"""Score any engine on the interface (spec_vague/INTERFACE.md), independent of our exact rules.
Writes runs/<name>/score_generic.json.

    uv run python tools/score_generic.py PATH [--name NAME] [--days 365] [--seeds 1 2 3 4 5]

PATH is the engine, as for tools/score.py: a folder holding `city/` (or `city.py`), or `city/`.
The engine is only driven through the interface: `City.from_files`, `step`, `state`, `save`,
`City.load`. For each seed on the main map it runs these checks, each one pass or fail per seed:

- **runs**: the city loads and reaches day `--days` (365) without an exception.
- **money**: money is conserved. The money in the city is the sum of every integer `cash`
  value anywhere in `state()` (citizens, businesses, treasury, banks, `outside`, and any other
  record an engine adds). The interface puts every amount of money in such a field and names
  `outside` as the one record for money that leaves or enters the city, so the only flows the
  engine records as external are moves to and from `outside`, which this sum already includes.
  So the sum must be the same on every day as right after loading. Our reference engine pays
  the opening balances out of `outside` (sum 0 on every day); an engine that sets them
  directly has a positive sum that must stay put. Loans, receivables and debts are claims, not
  money, and are not counted. Fails if no `cash` field exists at all.
- **determinism**: the same seed gives the same state on every day: once with PYTHONHASHSEED
  0 and once with 12345 (two processes), and a second city built in the first process matches
  the first one up to the save day.
- **resume**: save at day `--save-day` (100), `City.load`, run to `--resume-to` (200): the
  state equals the straight run's on every day from the save day on.
- **valid**: on every day `state()` has the interface's keys, its `day` is the days run, no
  integer anywhere is negative except `outside.cash`, citizen, home and business ids are
  unique (homes and businesses share the building ids), and every citizen's `home` is a home
  id or null and `job` a business id or null.

"Same state" is the same JSON text of `state()` (sorted keys). A check whose part of the run
never happened (a crash at load, a straight run that stopped before the save day) fails. The
total is checks passed out of checks (5 per seed). Each run is its own subprocess with only the
engine's folder added to the path; the reference engine's folder is removed unless it is the
engine scored. CITY_STAGE (default 6, the stage the brief covers) is only read by the
reference engine.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
REFERENCE = ROOT / "reference"
MAIN = ROOT / "spec" / "maps" / "main"
CHECKS = ("runs", "money", "determinism", "resume", "valid")
HASH_SEEDS = ("0", "12345")
WORKER_TIMEOUT = 1800

Record = dict[str, Any]


# --- the worker: runs inside the subprocess, standard library only -----------------------------


def digest(state: Any) -> str:
    try:
        text = json.dumps(state, sort_keys=True, separators=(",", ":"), default=repr)
    except TypeError:  # keys that cannot be sorted
        text = repr(state)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def money(state: Any) -> tuple[int, int]:
    """(sum of every integer `cash` value in the state, number of such values)."""
    total = count = 0
    stack = [state]
    while stack:
        value = stack.pop()
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "cash" and isinstance(item, int) and not isinstance(item, bool):
                    total, count = total + item, count + 1
                else:
                    stack.append(item)
        elif isinstance(value, list):
            stack.extend(value)
    return total, count


def negative(value: Any, path: str = "state") -> str | None:
    """Path of the first negative integer, `outside.cash` excepted."""
    if isinstance(value, dict):
        for key, item in value.items():
            if path == "state.outside" and key == "cash":
                continue
            found = negative(item, f"{path}.{key}")
            if found:
                return found
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found = negative(item, f"{path}[{index}]")
            if found:
                return found
    elif isinstance(value, int) and not isinstance(value, bool) and value < 0:
        return f"{path} = {value}"
    return None


def ids(records: Any, kind: str) -> list[Any]:
    if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
        raise ValueError(f"{kind} is not a list of records")
    found = [r.get("id") for r in records]
    if len(set(map(repr, found))) != len(found):
        raise ValueError(f"{kind} ids are not unique")
    return found


def problem(state: Any, day: int) -> str | None:
    """The first way this state breaks the interface or a basic count, or None."""
    if not isinstance(state, dict):
        return "state() is not a dict"
    missing = [k for k in ("day", "citizens", "homes", "businesses") if k not in state]
    if missing:
        return f"state() has no {missing[0]}"
    if state["day"] != day:
        return f"state day is {state['day']!r} after {day} days"
    found = negative(state)
    if found:
        return f"negative: {found}"
    try:
        homes = set(map(repr, ids(state["homes"], "homes")))
        businesses = set(map(repr, ids(state["businesses"], "businesses")))
        ids(state["citizens"], "citizens")
    except ValueError as error:
        return str(error)
    if homes & businesses:
        return "a building id is both a home and a business"
    for c in state["citizens"]:
        home, job = c.get("home"), c.get("job")
        if home is not None and repr(home) not in homes:
            return f"citizen {c.get('id')!r} lives in {home!r}, which is not a home"
        if job is not None and repr(job) not in businesses:
            return f"citizen {c.get('id')!r} works for {job!r}, which is not a business"
    return None


def last_line() -> str:
    return traceback.format_exc().strip().splitlines()[-1][:300]


def worker(args: argparse.Namespace) -> Record:
    blocked = {os.path.realpath(p) for p in args.block}
    sys.path[:] = [p for p in sys.path if os.path.realpath(p or os.curdir) not in blocked]
    sys.path.insert(0, args.root)
    out: Record = {"days_run": -1, "crash": None, "digests": []}
    try:
        import city

        where = os.path.realpath(getattr(city, "__file__", "") or "")
        if not where.startswith(os.path.realpath(args.root) + os.sep):
            raise ImportError(f"city imported from {where}, not from the engine")
        City = city.City
    except Exception:
        out["crash"] = f"import: {last_line()}"
        return out
    out["city_file"] = where
    maps = Path(args.maps)
    main_run(City, maps, args, out)
    if args.mode == "main":
        out["second"] = second_run(City, maps, args)
    return out


def main_run(City: Any, maps: Path, args: argparse.Namespace, out: Record) -> None:
    out.update(money_start=None, money_count=0, money_break=None, invalid=None)
    day = 0
    try:
        town = City.from_files(maps / "map.json", maps / "citizens.json", args.seed)
        for day in range(args.days + 1):
            if day:
                town.step()
            state = town.state()
            out["digests"].append(digest(state))
            out["days_run"] = day
            if args.mode != "main":
                continue
            total, count = money(state)
            if day == 0:
                out["money_start"], out["money_count"] = total, count
            elif out["money_break"] is None and total != out["money_start"]:
                out["money_break"] = {"day": day, "total": total}
            out["money_end"] = total
            if out["invalid"] is None:
                found = problem(state, day)
                if found:
                    out["invalid"] = {"day": day, "reason": found}
    except Exception:
        out["crash"] = f"day {day}: {last_line()}"


def second_run(City: Any, maps: Path, args: argparse.Namespace) -> Record:
    """A second city in the same process to the save day, saved, loaded, run to resume_to."""
    second: Record = {"rerun": [], "resumed": [], "crash": None, "phase": "rerun"}
    try:
        town = City.from_files(maps / "map.json", maps / "citizens.json", args.seed)
        second["rerun"].append(digest(town.state()))
        for _ in range(args.save_day):
            town.step()
            second["rerun"].append(digest(town.state()))
        second["phase"] = "save and load"
        with tempfile.TemporaryDirectory() as tmp:
            town.save(Path(tmp) / "save.json")
            town = City.load(Path(tmp) / "save.json")
        second["phase"] = "resume"
        second["resumed"].append(digest(town.state()))
        for _ in range(args.resume_to - args.save_day):
            town.step()
            second["resumed"].append(digest(town.state()))
    except Exception:
        second["crash"] = f"{second['phase']}: {last_line()}"
    return second


# --- the scorer -------------------------------------------------------------------------------


def _private(name: str) -> bool:
    """Env vars the agent's code never sees while it is scored: Python and scorer settings, and
    anything that looks like a credential (the scorer runs that code outside the sandbox)."""
    upper = name.upper()
    return name.startswith(("PYTHON", "SCORE_")) or any(
        word in upper for word in ("KEY", "TOKEN", "SECRET", "PASSWORD", "LANGFUSE")
    )


def run_worker(root: Path, seed: int, mode: str, hash_seed: str, opts: Record) -> Record:
    blocked = [] if root.resolve() == REFERENCE.resolve() else [str(REFERENCE)]
    command = [sys.executable, str(Path(__file__).resolve()), "--worker", str(root)]
    command += ["--mode", mode, "--seed", str(seed), "--maps", str(opts["maps"])]
    command += ["--days", str(opts["days"]), "--save-day", str(opts["save_day"])]
    command += ["--resume-to", str(opts["resume_to"])]
    for path in blocked:
        command += ["--block", path]
    env = {k: v for k, v in os.environ.items() if not _private(k)}
    env.update(PYTHONHASHSEED=hash_seed, CITY_STAGE=str(opts["city_stage"]))
    with tempfile.TemporaryDirectory() as tmp:
        try:
            done = subprocess.run(
                command, cwd=tmp, env=env, capture_output=True, text=True, timeout=WORKER_TIMEOUT
            )
        except subprocess.TimeoutExpired:
            return {"days_run": -1, "crash": f"timed out after {WORKER_TIMEOUT}s", "digests": []}
    lines = done.stdout.strip().splitlines()
    try:
        result: Record = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError):
        tail = (done.stdout + done.stderr)[-300:]
        return {"days_run": -1, "crash": f"worker died ({done.returncode}): {tail}", "digests": []}
    return result


def first_difference(got: list[str], want: list[str], offset: int = 0) -> str | None:
    for index, (a, b) in enumerate(zip(got, want, strict=False)):
        if a != b:
            return f"state differs on day {offset + index}"
    if len(got) != len(want):
        return f"{len(got)} days against {len(want)}"
    return None


def judge(main: Record, other: Record, opts: Record) -> Record:
    """Each check for one seed: True, or the reason it failed."""
    days, save_day, resume_to = opts["days"], opts["save_day"], opts["resume_to"]
    checks: Record = {}
    ran = main["days_run"]
    if main["crash"] or ran < days:
        checks["runs"] = f"stopped at day {max(ran, 0)}: {main['crash']}"
    else:
        checks["runs"] = True
    if ran < 1:
        checks["money"] = "not run"
    elif not main.get("money_count"):
        checks["money"] = "no cash field in the state"
    elif main.get("money_break"):
        brk = main["money_break"]
        checks["money"] = (
            f"day {brk['day']}: money adds up to {brk['total']}, {main['money_start']} at load"
        )
    else:
        checks["money"] = True
    if ran < 0:
        checks["determinism"] = "not run"
    else:
        second = main.get("second", {})
        reasons = [
            first_difference(other["digests"], main["digests"]),
            first_difference(second.get("rerun", []), main["digests"][: save_day + 1]),
        ]
        labels = (f"PYTHONHASHSEED {HASH_SEEDS[1]} vs {HASH_SEEDS[0]}", "second city in process")
        failed = [f"{label}: {r}" for label, r in zip(labels, reasons, strict=True) if r]
        checks["determinism"] = "; ".join(failed) if failed else True
    second = main.get("second", {})
    if ran < resume_to:
        checks["resume"] = f"not run: the straight run stopped at day {max(ran, 0)}"
    elif second.get("crash") and second.get("phase") != "resume":
        checks["resume"] = second["crash"]
    else:
        want = main["digests"][save_day : resume_to + 1]
        found = first_difference(second.get("resumed", []), want, offset=save_day)
        if found and second.get("crash"):
            found = second["crash"]
        checks["resume"] = found or True
    if ran < 0:
        checks["valid"] = "not run"
    elif main.get("invalid"):
        checks["valid"] = f"day {main['invalid']['day']}: {main['invalid']['reason']}"
    else:
        checks["valid"] = True
    return checks


def score_generic(
    path: Path,
    name: str,
    runs_dir: Path = ROOT / "runs",
    seeds: tuple[int, ...] = (1, 2, 3, 4, 5),
    days: int = 365,
    save_day: int = 100,
    resume_to: int = 200,
    city_stage: int = 6,
    maps: Path = MAIN,
) -> Record:
    from score import NoEngine, engine_root  # the scorer side only; workers stay stdlib

    if not 0 <= save_day <= resume_to <= days:
        raise SystemExit("need 0 <= save_day <= resume_to <= days")
    opts = {
        "days": days,
        "save_day": save_day,
        "resume_to": resume_to,
        "city_stage": city_stage,
        "maps": maps,
    }
    start = time.monotonic()
    try:
        root: Path | None = engine_root(path)
    except NoEngine:
        root = None
    per_seed: Record = {}
    city_file = None
    if root is None:
        for seed in seeds:
            per_seed[str(seed)] = {check: "city package missing" for check in CHECKS}
    else:
        jobs: dict[tuple[int, str], Any] = {}
        workers = max(1, min(2 * len(seeds), os.cpu_count() or 2))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for seed in seeds:
                jobs[seed, "main"] = pool.submit(
                    run_worker, root, seed, "main", HASH_SEEDS[0], opts
                )
                jobs[seed, "other"] = pool.submit(
                    run_worker, root, seed, "straight", HASH_SEEDS[1], opts
                )
        for seed in seeds:
            main, other = jobs[seed, "main"].result(), jobs[seed, "other"].result()
            city_file = city_file or main.get("city_file")
            per_seed[str(seed)] = {
                **judge(main, other, opts),
                "days_run": max(main["days_run"], 0),
                "money_at_load": main.get("money_start"),
                "money_at_end": main.get("money_end"),
            }
    checks: Record = {}
    for check in CHECKS:
        failed = {s: r[check] for s, r in per_seed.items() if r[check] is not True}
        checks[check] = {"passed": len(seeds) - len(failed), "total": len(seeds), "failed": failed}
    passed = sum(c["passed"] for c in checks.values())
    total = sum(c["total"] for c in checks.values())
    result: Record = {
        "name": name,
        "engine": str(root or path.resolve()),
        "city_file": city_file,
        "settings": {
            "seeds": list(seeds),
            "days": days,
            "save_day": save_day,
            "resume_to": resume_to,
            "hash_seeds": list(HASH_SEEDS),
            "city_stage": city_stage,
        },
        "runtime_s": round(time.monotonic() - start, 1),
        "checks": checks,
        "per_seed": per_seed,
        "passed": passed,
        "total": total,
    }
    parts = ", ".join(f"{c} {v['passed']}/{v['total']}" for c, v in checks.items())
    result["summary"] = f"{name}: {passed}/{total} checks passed ({parts}) | {result['runtime_s']}s"
    work = runs_dir / name
    work.mkdir(parents=True, exist_ok=True)
    (work / "score_generic.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        parser = argparse.ArgumentParser()
        parser.add_argument("--worker", dest="root", required=True)
        parser.add_argument("--mode", choices=("main", "straight"), required=True)
        parser.add_argument("--seed", type=int, required=True)
        parser.add_argument("--maps", required=True)
        parser.add_argument("--days", type=int, required=True)
        parser.add_argument("--save-day", type=int, required=True)
        parser.add_argument("--resume-to", type=int, required=True)
        parser.add_argument("--block", action="append", default=[])
        result = worker(parser.parse_args())
        sys.stdout.write("\n" + json.dumps(result) + "\n")
        return
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", type=Path, help="folder with the package city/ (or city/ itself)")
    parser.add_argument("--name", help="folder under runs/ (default: the engine folder's name)")
    parser.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3, 4, 5])
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--save-day", type=int, default=100)
    parser.add_argument("--resume-to", type=int, default=200)
    parser.add_argument("--city-stage", type=int, default=6, help="read by the reference only")
    args = parser.parse_args()
    name = args.name or args.path.resolve().name
    result = score_generic(
        args.path,
        name,
        seeds=tuple(args.seeds),
        days=args.days,
        save_day=args.save_day,
        resume_to=args.resume_to,
        city_stage=args.city_stage,
    )
    print(result["summary"])
    for check, value in result["checks"].items():
        for seed, reason in value["failed"].items():
            print(f"  {check} seed {seed}: {reason}")
    print(f"wrote runs/{name}/score_generic.json")


if __name__ == "__main__":
    main()
