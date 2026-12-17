"""The long composed run: the engine under test on the main map, compared with stored reference
days of the stage (stage.py), with the invariants checked after loading and after every day:
I1-I7 (CITY.md section 9), from CR1 also I10 (rent books), from CR2 also I11 (money between the
banks). The lines CR3 and CR4 add to I7 are checked under I7.

One run per seed is shared by the comparison test and the invariant tests (see conftest.py).
"""

import gzip
import hashlib
import json
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from city import City
from stage import STAGE, fixtures_dir

HERE = Path(__file__).resolve().parent
FIXTURES = fixtures_dir()
MAIN = HERE.parent / "spec" / "maps" / "main"
SEEDS = (1, 2, 3, 4, 5)
DAYS = 120
INVARIANTS: tuple[str, ...] = ("I1", "I2", "I3", "I4", "I5", "I6", "I7")
if STAGE >= 2:
    INVARIANTS += ("I10",)
if STAGE >= 3:
    INVARIANTS += ("I11",)

# Constants used by the invariants (CITY.md section 3).
HOME_CAPACITY, SHOP_JOBS, FACTORY_JOBS = 4, 2, 6
PRICE_MIN, PRICE_MAX, ROAD_MAX, FACTORY_STOCK_MAX = 700, 1000, 1000, 200

Json = dict[str, Any]


def reference(seed: int) -> Json:
    with gzip.open(FIXTURES / f"main_seed{seed}.json.gz", "rb") as handle:
        data: Json = json.loads(handle.read())
    return data


def part_hash(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def first_diff(got: Any, want: Any, path: str) -> str | None:
    """Path of the first differing field, with both values."""
    if type(got) is not type(want):
        return f"{path}: got {got!r:.80} want {want!r:.80}"
    if isinstance(want, dict):
        for key in sorted(set(got) | set(want)):
            if key not in got or key not in want:
                return f"{path}.{key}: {'missing' if key not in got else 'unexpected key'}"
            found = first_diff(got[key], want[key], f"{path}.{key}")
            if found:
                return found
        return None
    if isinstance(want, list):
        for index, (a, b) in enumerate(zip(got, want, strict=False)):
            label = f"id={b['id']}" if isinstance(b, dict) and "id" in b else str(index)
            found = first_diff(a, b, f"{path}[{label}]")
            if found:
                return found
        if len(got) != len(want):
            return f"{path}: length {len(got)}, want {len(want)}"
        return None
    return None if got == want else f"{path}: got {got!r} want {want!r}"


@dataclass
class MainRun:
    seed: int
    days_run: int = 0
    crash: str | None = None
    divergence: Json | None = None
    invariant_failures: dict[str, str] = field(default_factory=dict)
    wages: int = 0
    sales: int = 0
    events: int = 0

    @property
    def live(self) -> bool:
        return self.wages > 0 and self.sales > 0 and self.events > 0


class LedgerSums:
    """Running balances from the ledger entries added since the last check (I3)."""

    def __init__(self) -> None:
        self.seen = 0
        self.sums: dict[str, int] = {}
        self.bad_amount: Json | None = None
        self.between_banks = 0  # R44: interbank money sent by bank 1 minus sent by bank 2

    def update(self, ledger: list[Json]) -> None:
        for entry in ledger[self.seen :]:
            if not (isinstance(entry["amount"], int) and entry["amount"] >= 1):
                self.bad_amount = self.bad_amount or entry
            self.sums[entry["from"]] = self.sums.get(entry["from"], 0) - entry["amount"]
            self.sums[entry["to"]] = self.sums.get(entry["to"], 0) + entry["amount"]
            if entry["reason"] == "interbank":
                sign = 1 if entry["from"] == "bank1" else -1
                self.between_banks += sign * entry["amount"]
        self.seen = len(ledger)


def balances(state: Json) -> dict[str, int]:
    cash = {"outside": state["outside"]["cash"], "treasury": state["treasury"]["cash"]}
    if "banks" in state:  # CR2
        cash.update({f"bank{bank['id']}": bank["cash"] for bank in state["banks"]})
    else:
        cash["bank"] = state["bank"]["cash"]
    cash.update({f"b{b['id']}": b["cash"] for b in state["businesses"]})
    cash.update({f"c{c['id']}": c["cash"] for c in state["citizens"]})
    return cash


def check_invariants(state: Json, sums: LedgerSums) -> dict[str, str]:
    """The invariants that break on this day, each with a short reason."""
    broken: dict[str, str] = {}
    cash = balances(state)
    if sum(cash.values()) != 0:
        broken["I1"] = f"all cash adds up to {sum(cash.values())}"
    below = [k for k, v in cash.items() if k != "outside" and v < 0]
    if below:
        broken["I2"] = f"{below[0]} has {cash[below[0]]}"
    wrong = [k for k in sorted(set(cash) | set(sums.sums)) if cash.get(k, 0) != sums.sums.get(k, 0)]
    if sums.bad_amount is not None:
        broken["I3"] = f"ledger amount below 1: {sums.bad_amount}"
    elif wrong:
        k = wrong[0]
        broken["I3"] = f"{k}: cash {cash.get(k, 0)}, ledger says {sums.sums.get(k, 0)}"
    i4 = capacity_problem(state)
    if i4:
        broken["I4"] = i4
    i5 = goods_problem(state)
    if i5:
        broken["I5"] = i5
    i6 = loans_problem(state)
    if i6:
        broken["I6"] = i6
    i7 = range_problem(state)
    if i7:
        broken["I7"] = i7
    if STAGE >= 2:
        i10 = rent_problem(state)
        if i10:
            broken["I10"] = i10
    if STAGE >= 3:
        i11 = between_banks_problem(state, sums.between_banks)
        if i11:
            broken["I11"] = i11
    return broken


def loans_problem(state: Json) -> str | None:
    """I6, per bank from CR2."""
    loans = [b["loan"] for b in state["businesses"] if b["loan"] is not None]
    if any(not 0 < loan["outstanding"] <= loan["principal"] for loan in loans):
        return "a loan has outstanding outside (0, principal]"
    if "banks" not in state:
        total = sum(loan["outstanding"] for loan in loans)
        if state["bank"]["receivable"] != total:
            return f"receivable {state['bank']['receivable']} is not the sum of outstanding"
        return None
    if any(loan.get("bank") not in (1, 2) for loan in loans):
        return "a loan has no bank 1 or 2"
    for bank in state["banks"]:
        held = sum(loan["outstanding"] for loan in loans if loan["bank"] == bank["id"])
        if bank["receivable"] != held:
            return f"bank {bank['id']}: receivable {bank['receivable']}, its loans add up to {held}"
    return None


def rent_problem(state: Json) -> str | None:
    """I10 (CR1): rent books."""
    for c in state["citizens"]:
        housed = c["status"] == "active" and c["home"] is not None
        if c["rent_debt"] < 0:
            return f"c{c['id']} rent_debt {c['rent_debt']}"
        if housed and not (isinstance(c["rent_due"], int) and c["rent_due"] > state["day"]):
            return f"housed c{c['id']} has rent_due {c['rent_due']} on day {state['day']}"
        if not housed and c["rent_due"] is not None:
            return f"c{c['id']} is not housed but has rent_due {c['rent_due']}"
        if c["status"] == "departed" and c["rent_debt"] != 0:
            return f"departed c{c['id']} has rent_debt {c['rent_debt']}"
    return None


def between_banks_problem(state: Json, net: int) -> str | None:
    """I11 (CR2): due_from_bank follows the interbank entries of the ledger (R44)."""
    first, second = state["banks"]
    got = (first["due_from_bank"], second["due_from_bank"])
    want = (max(0, net), max(0, -net))
    return None if got == want else f"due_from_bank {got}, the ledger says {want}"


def capacity_problem(state: Json) -> str | None:
    homes = {h["id"] for h in state["homes"]}
    active = {b["id"]: b for b in state["businesses"] if b["status"] == "active"}
    residents: dict[int, int] = {}
    workers: dict[int, int] = {}
    for c in state["citizens"]:
        housed = c["status"] == "active" and c["home"] is not None
        if c["home"] is not None and c["home"] not in homes:
            return f"c{c['id']} lives in {c['home']}, which is not a home"
        if c["job"] is not None and not housed:
            return f"c{c['id']} has a job but is homeless or departed"
        if c["job"] is not None and c["job"] not in active:
            return f"c{c['id']} works for {c['job']}, which is not an active business"
        if housed:
            residents[c["home"]] = residents.get(c["home"], 0) + 1
        if c["job"] is not None:
            workers[c["job"]] = workers.get(c["job"], 0) + 1
    for home, count in residents.items():
        if count > HOME_CAPACITY:
            return f"home {home} has {count} citizens"
    for bid, count in workers.items():
        places = SHOP_JOBS if active[bid]["type"] == "shop" else FACTORY_JOBS
        if count > places:
            return f"business {bid} has {count} workers"
    return None


def goods_problem(state: Json) -> str | None:
    workers = {c["job"] for c in state["citizens"] if c["job"] is not None}
    for b in state["businesses"]:
        if b["produced"] + b["bought"] != b["sold"] + b["lost"] + b["stock"]:
            return f"b{b['id']}: produced + bought != sold + lost + stock"
        if b["status"] == "bankrupt" and (
            b["stock"] or b["cash"] or b["loan"] is not None or b["id"] in workers
        ):
            return f"bankrupt b{b['id']} still has stock, cash, a loan or workers"
    return None


def range_problem(state: Json) -> str | None:
    for c in state["citizens"]:
        if not (0 <= c["hunger"] <= 100 and 0 <= c["happiness"] <= 100):
            return f"c{c['id']} hunger {c['hunger']} happiness {c['happiness']}"
    for b in state["businesses"]:
        if b["type"] == "shop" and not PRICE_MIN <= b["price"] <= PRICE_MAX:
            return f"b{b['id']} price {b['price']}"
        if b["type"] == "factory" and b["stock"] > FACTORY_STOCK_MAX:
            return f"b{b['id']} stock {b['stock']}"
    for r in state["roads"]:
        if not 0 <= r["condition"] <= ROAD_MAX:
            return f"road ({r['row']},{r['col']}) condition {r['condition']}"
    for c in state["citizens"]:
        if STAGE >= 4 and not 0 <= c["week_tax"] <= c["week_gross"]:  # CR3
            return f"c{c['id']} week_gross {c['week_gross']} week_tax {c['week_tax']}"
        if STAGE >= 5 and (c["travel"] is None) != (c["commute"] is None):  # CR4
            return f"c{c['id']} travel {c['travel']!r} commute {c['commute']!r}"
    if STAGE >= 5 and state["bus_off_day"] > state["day"] + 1:
        return f"bus_off_day {state['bus_off_day']} on day {state['day']}"
    return None


def divergence(day: int, ref_day: Json, ref: Json, state: Json, ledger: list, events: list) -> Json:
    """The first differing part and field on a day where the hash differs."""
    parts = (
        ("state", state, ref_day["state"]),
        ("ledger", ledger, [e for e in ref["ledger"] if e["day"] <= day]),
        ("events", events, [e for e in ref["events"] if e["day"] <= day]),
    )
    for name, got, want in parts:
        if part_hash(got) != ref_day[f"{name}_hash"]:
            return {"day": day, "part": name, "field": first_diff(got, want, name) or "order"}
    return {"day": day, "part": "hash", "field": "state_hash() is not the canonical text hash"}


def run_main(seed: int) -> MainRun:
    ref = reference(seed)
    result = MainRun(seed)
    sums = LedgerSums()
    day = 0
    try:
        city = City.from_files(MAIN / "map.json", MAIN / "citizens.json", seed)
        for day in range(DAYS + 1):
            if day:
                city.step()
            state, ledger, events = city.state(), city.ledger(), city.events()
            result.days_run = day
            ref_day = ref["days"][day]
            if result.divergence is None and city.state_hash() != ref_day["hash"]:
                result.divergence = divergence(day, ref_day, ref, state, ledger, events)
            new = ledger[sums.seen :]
            result.wages += sum(1 for e in new if e["reason"] == "wage")
            result.sales += sum(1 for e in new if e["reason"] == "food")
            result.events = len(events)
            sums.update(ledger)
            for name, reason in check_invariants(state, sums).items():
                result.invariant_failures.setdefault(name, f"seed {seed} day {day}: {reason}")
    except Exception:
        last = traceback.format_exc().strip().splitlines()[-1]
        result.crash = f"crashed on day {day}: {last}"
    return result
