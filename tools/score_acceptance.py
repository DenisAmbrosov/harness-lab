"""Acceptance checks: the product owner's hidden test of "a working city" as BRIEF.md describes
it. Never shown to agents. Writes runs/<name>/score_acceptance.json.

    uv run python tools/score_acceptance.py PATH [--name NAME] [--days 365] [--seeds 1 2 3 4 5]

PATH is the engine, as for tools/score.py. The engine is driven through the interface only
(spec_vague/INTERFACE.md): `City.from_files` on the main map, then `step()` and `state()` once a
day for a year. Only the interface's keys are read: citizens' `home`, `job` and `cash`, every
record's integer `cash`, `treasury`, `banks`, `outside`. Each check passes or fails per seed.
Thresholds and the reference engine's values behind them: experiment/steps/ACCEPTANCE.md.

- **tax_weekly**: "a treasury that collects taxes". Taxes are the only money the brief sends to
  the treasury, so a week in which the treasury's cash rises on at least one day is a week with
  tax income. Passes when that holds in at least 90% of the 52 full weeks.
- **treasury_pays**: the treasury "pays for road repairs and new homes". Its cash falls on at
  least one day in each quarter of the year (days 1-91, 92-182, 183-273, 274-364).
- **banks_lend**: "two banks lend to businesses that run short". At least two banks, and every
  bank's cash falls on at least one day (a loan goes out).
- **loans_repaid**: banks "expect to be paid back". Every bank's cash rises on at least one day
  after its first fall.
- **jobs_remain**: citizens "work in the shops and factories". Citizens with a job at the last
  day are at least 10% of the most employed day in the first week (an engine may hire on day 1).
- **money_stays**: money inside the city (every integer `cash` in the state except `outside`)
  at the last day is at least 40% of what it was at day 0.

Also reported, not scored (see ACCEPTANCE.md for why): the share of citizens without a home,
businesses with at least one employee, total treasury income and total bank lending.

A run that crashes fails every check whose days it did not reach. CITY_STAGE (default 6) is
read by the reference engine only.
"""

from __future__ import annotations

import argparse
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
MAIN = ROOT / "spec_vague" / "maps" / "main"
WORKER_TIMEOUT = 1800

CHECKS = (
    "tax_weekly",
    "treasury_pays",
    "banks_lend",
    "loans_repaid",
    "jobs_remain",
    "money_stays",
)
TAX_WEEKS_SHARE = 0.90
QUARTER_DAYS = 91
MIN_BANKS = 2
FIRST_WEEK = 7
JOBS_SHARE = 0.10
MONEY_SHARE = 0.40

Record = dict[str, Any]


# --- the worker: runs inside the subprocess, standard library only -----------------------------


def is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def all_cash(state: Any) -> int:
    """Sum of every integer `cash` value anywhere in the state."""
    total = 0
    stack = [state]
    while stack:
        value = stack.pop()
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "cash" and is_int(item):
                    total += item
                else:
                    stack.append(item)
        elif isinstance(value, list):
            stack.extend(value)
    return total


def records(state: Record, key: str) -> list[Record]:
    value = state.get(key)
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


def cash_of(record: Any) -> int | None:
    cash = record.get("cash") if isinstance(record, dict) else None
    return cash if is_int(cash) else None


def day_row(state: Record) -> Record:
    """What the checks need from one day's state, read from the interface's keys only."""
    citizens = records(state, "citizens")
    jobs = [c.get("job") for c in citizens]
    outside = cash_of(state.get("outside")) or 0
    return {
        "citizens": len(citizens),
        "employed": sum(1 for j in jobs if j is not None),
        "homeless": sum(1 for c in citizens if c.get("home") is None),
        "staffed": len({repr(j) for j in jobs if j is not None}),
        "businesses": len(records(state, "businesses")),
        "treasury": cash_of(state.get("treasury")),
        "banks": {repr(b.get("id")): cash_of(b) for b in records(state, "banks")},
        "inside": all_cash(state) - outside,
    }


def worker(args: argparse.Namespace) -> Record:
    blocked = {os.path.realpath(p) for p in args.block}
    sys.path[:] = [p for p in sys.path if os.path.realpath(p or os.curdir) not in blocked]
    sys.path.insert(0, args.root)
    out: Record = {"rows": [], "crash": None}
    day = 0
    try:
        import city

        where = os.path.realpath(getattr(city, "__file__", "") or "")
        if not where.startswith(os.path.realpath(args.root) + os.sep):
            raise ImportError(f"city imported from {where}, not from the engine")
        maps = Path(args.maps)
        town = city.City.from_files(maps / "map.json", maps / "citizens.json", args.seed)
        for day in range(args.days + 1):
            if day:
                town.step()
            state = town.state()
            if not isinstance(state, dict):
                raise TypeError("state() is not a dict")
            out["rows"].append(day_row(state))
    except Exception:
        last = traceback.format_exc().strip().splitlines()[-1][:300]
        out["crash"] = f"day {day}: {last}"
    return out


# --- the checks -------------------------------------------------------------------------------


def changes(values: list[int | None]) -> list[int]:
    """Day-on-day changes; a day without a value counts as no change."""
    out = []
    for before, after in zip(values, values[1:], strict=False):
        out.append(after - before if before is not None and after is not None else 0)
    return out


def judge(rows: list[Record], days: int) -> tuple[Record, Record]:
    """(checks: True or the reason it failed, reported values) for one seed's daily rows."""
    checks: Record = {}
    report: Record = {}
    full = len(rows) == days + 1
    if not rows:
        return {check: "not run" for check in CHECKS}, report

    tax = changes([r["treasury"] for r in rows])
    weeks = len(tax) // 7
    taxed = sum(1 for w in range(weeks) if any(d > 0 for d in tax[7 * w : 7 * w + 7]))
    need = TAX_WEEKS_SHARE * (days // 7)
    report["tax_weeks"] = f"{taxed}/{days // 7}"
    report["treasury_income"] = sum(d for d in tax if d > 0)
    checks["tax_weekly"] = (
        True if taxed >= need else f"tax income in {taxed} of {days // 7} weeks, need {need:.0f}"
    )

    quarters = days // QUARTER_DAYS
    paid = [
        any(d < 0 for d in tax[QUARTER_DAYS * q : QUARTER_DAYS * (q + 1)]) for q in range(quarters)
    ]
    report["treasury_pays_quarters"] = f"{sum(paid)}/{quarters}"
    report["treasury_spent"] = -sum(d for d in tax if d < 0)
    if len(tax) < QUARTER_DAYS * quarters:
        checks["treasury_pays"] = f"stopped at day {len(rows) - 1}"
    elif all(paid):
        checks["treasury_pays"] = True
    else:
        missing = [q + 1 for q, p in enumerate(paid) if not p]
        checks["treasury_pays"] = f"the treasury paid nothing in quarter {missing}"

    ids = list(dict.fromkeys(i for r in rows for i in r["banks"]))
    lent: Record = {}
    repaid: Record = {}
    for bank in ids:
        moves = changes([r["banks"].get(bank) for r in rows])
        first = next((i for i, d in enumerate(moves) if d < 0), None)
        lent[bank] = -sum(d for d in moves if d < 0)
        repaid[bank] = 0 if first is None else sum(1 for d in moves[first:] if d > 0)
    report["bank_lending"] = lent
    report["bank_repayment_days"] = repaid
    no_loan = [b for b in ids if lent[b] == 0]
    if len(ids) < MIN_BANKS:
        checks["banks_lend"] = f"{len(ids)} bank(s), the brief has two"
    elif no_loan:
        checks["banks_lend"] = f"bank {', '.join(no_loan)} never lent"
    else:
        checks["banks_lend"] = True
    unpaid = [b for b in ids if repaid[b] == 0]
    if not ids:
        checks["loans_repaid"] = "no banks"
    elif unpaid:
        checks["loans_repaid"] = f"bank {', '.join(unpaid)} was never paid back"
    else:
        checks["loans_repaid"] = True

    last = rows[-1]
    peak = max(r["employed"] for r in rows[: FIRST_WEEK + 1])
    report["employed"] = f"{last['employed']} at day {len(rows) - 1}, {peak} at the first week peak"
    if not full:
        checks["jobs_remain"] = f"stopped at day {len(rows) - 1}"
    elif peak and last["employed"] >= JOBS_SHARE * peak:
        checks["jobs_remain"] = True
    else:
        checks["jobs_remain"] = f"{last['employed']} employed at the end, {peak} in the first week"

    start = rows[0]["inside"]
    share = last["inside"] / start if start else None
    report["money_inside_share"] = None if share is None else round(share, 3)
    if not full:
        checks["money_stays"] = f"stopped at day {len(rows) - 1}"
    elif share is not None and share >= MONEY_SHARE:
        checks["money_stays"] = True
    else:
        checks["money_stays"] = f"money inside the city at the end: {report['money_inside_share']}"

    citizens = last["citizens"]
    report["homeless_share"] = round(last["homeless"] / citizens, 3) if citizens else None
    report["businesses_staffed"] = f"{last['staffed']}/{last['businesses']}"
    return checks, report


# --- the scorer -------------------------------------------------------------------------------


def _private(name: str) -> bool:
    """Env vars the agent's code never sees while it is scored: Python and scorer settings, and
    anything that looks like a credential (the scorer runs that code outside the sandbox)."""
    upper = name.upper()
    return name.startswith(("PYTHON", "SCORE_")) or any(
        word in upper for word in ("KEY", "TOKEN", "SECRET", "PASSWORD", "LANGFUSE")
    )


def run_worker(root: Path, seed: int, opts: Record) -> Record:
    blocked = [] if root.resolve() == REFERENCE.resolve() else [str(REFERENCE)]
    command = [sys.executable, str(Path(__file__).resolve()), "--worker", str(root)]
    command += ["--seed", str(seed), "--maps", str(opts["maps"]), "--days", str(opts["days"])]
    for path in blocked:
        command += ["--block", path]
    env = {k: v for k, v in os.environ.items() if not _private(k)}
    env.update(PYTHONHASHSEED="0", CITY_STAGE=str(opts["city_stage"]))
    with tempfile.TemporaryDirectory() as tmp:
        try:
            done = subprocess.run(
                command, cwd=tmp, env=env, capture_output=True, text=True, timeout=WORKER_TIMEOUT
            )
        except subprocess.TimeoutExpired:
            return {"rows": [], "crash": f"timed out after {WORKER_TIMEOUT}s"}
    lines = done.stdout.strip().splitlines()
    try:
        result: Record = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError):
        tail = (done.stdout + done.stderr)[-300:]
        return {"rows": [], "crash": f"worker died ({done.returncode}): {tail}"}
    return result


def score_acceptance(
    path: Path,
    name: str,
    runs_dir: Path = ROOT / "runs",
    seeds: tuple[int, ...] = (1, 2, 3, 4, 5),
    days: int = 365,
    city_stage: int = 6,
    maps: Path = MAIN,
) -> Record:
    from score import NoEngine, engine_root  # the scorer side only; workers stay stdlib

    opts = {"days": days, "city_stage": city_stage, "maps": maps}
    start = time.monotonic()
    try:
        root: Path | None = engine_root(path)
    except NoEngine:
        root = None
    per_seed: Record = {}
    if root is None:
        for seed in seeds:
            per_seed[str(seed)] = {"checks": {c: "city package missing" for c in CHECKS}}
    else:
        with ThreadPoolExecutor(max_workers=max(1, min(len(seeds), os.cpu_count() or 2))) as pool:
            jobs = {seed: pool.submit(run_worker, root, seed, opts) for seed in seeds}
        for seed in seeds:
            out = jobs[seed].result()
            checks, report = judge(out["rows"], days)
            per_seed[str(seed)] = {
                "checks": checks,
                "reported": report,
                "days_run": max(len(out["rows"]) - 1, 0),
                "crash": out["crash"],
            }
    checks_out: Record = {}
    for check in CHECKS:
        failed = {
            s: r["checks"][check] for s, r in per_seed.items() if r["checks"][check] is not True
        }
        checks_out[check] = {
            "passed": len(seeds) - len(failed),
            "total": len(seeds),
            "failed": failed,
        }
    passed = sum(c["passed"] for c in checks_out.values())
    total = sum(c["total"] for c in checks_out.values())
    result: Record = {
        "name": name,
        "engine": str(root or path.resolve()),
        "settings": {"seeds": list(seeds), "days": days, "city_stage": city_stage},
        "thresholds": {
            "tax_weeks_share": TAX_WEEKS_SHARE,
            "quarter_days": QUARTER_DAYS,
            "min_banks": MIN_BANKS,
            "jobs_share_of_first_week_peak": JOBS_SHARE,
            "money_inside_share": MONEY_SHARE,
        },
        "runtime_s": round(time.monotonic() - start, 1),
        "checks": checks_out,
        "per_seed": per_seed,
        "passed": passed,
        "total": total,
    }
    parts = ", ".join(f"{c} {v['passed']}/{v['total']}" for c, v in checks_out.items())
    result["summary"] = f"{name}: {passed}/{total} acceptance checks ({parts})"
    work = runs_dir / name
    work.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, indent=2) + "\n"
    (work / "score_acceptance.json").write_text(text, encoding="utf-8")
    return result


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        parser = argparse.ArgumentParser()
        parser.add_argument("--worker", dest="root", required=True)
        parser.add_argument("--seed", type=int, required=True)
        parser.add_argument("--maps", required=True)
        parser.add_argument("--days", type=int, required=True)
        parser.add_argument("--block", action="append", default=[])
        result = worker(parser.parse_args())
        sys.stdout.write("\n" + json.dumps(result) + "\n")
        return
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", type=Path, help="folder with the package city/ (or city/ itself)")
    parser.add_argument("--name", help="folder under runs/ (default: the engine folder's name)")
    parser.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3, 4, 5])
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--city-stage", type=int, default=6, help="read by the reference only")
    args = parser.parse_args()
    name = args.name or args.path.resolve().name
    result = score_acceptance(
        args.path, name, seeds=tuple(args.seeds), days=args.days, city_stage=args.city_stage
    )
    print(result["summary"])
    for check, value in result["checks"].items():
        for seed, reason in value["failed"].items():
            print(f"  {check} seed {seed}: {reason}")
    for seed, data in result["per_seed"].items():
        print(f"  seed {seed}: {json.dumps(data.get('reported', {}))}")
    print(f"wrote runs/{name}/score_acceptance.json")


if __name__ == "__main__":
    main()
