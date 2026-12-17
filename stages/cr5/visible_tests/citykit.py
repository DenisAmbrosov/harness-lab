"""Helpers for the visible tests: build small cities through the engine contract only.

A test writes a map file and a citizens file, loads them with `City.from_files`, and can then
change the saved city and load it back with `City.load` (a save file is format 2, CR5). Cash
is only ever set through the opening balances, so the ledger always matches the state.

The small map used by most tests:

    col  0 1 2
    row 0  H # S      home 1 at (0,0), shop 2 at (0,2), both with entrance (0,1)
    row 1  . # .
    row 2  F # H      factory 3 at (2,0), home 4 at (2,2), both with entrance (2,1)

From home 1 the shop is 0 road tiles away and the factory 2.
"""

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from city import City

SMALL = ["H#S", ".#.", "F#H"]
HOME_1, SHOP_2, FACTORY_3, HOME_4 = 1, 2, 3, 4

Json = dict[str, Any]


def citizen(cid: int, home: int | None, cash: int = 0, hunger: int = 0) -> Json:
    return {"id": cid, "home": home, "cash": cash, "hunger": hunger}


def make_city(
    tmp_path: Path,
    tiles: list[str],
    citizens: list[Json] | None = None,
    *,
    seed: int = 0,
    treasury: int = 0,
    bank: int = 0,
    shop: int = 0,
    factory: int = 0,
    business_cash: list[Json] | None = None,
    road_condition: list[Json] | None = None,
) -> City:
    """Write the two input files (formats.md) into tmp_path and load them at day 0."""
    city_map = {
        "rows": len(tiles),
        "cols": len(tiles[0]),
        "tiles": tiles,
        "treasury_cash": treasury,
        "bank_cash": bank,
        "shop_cash": shop,
        "factory_cash": factory,
        "business_cash": business_cash or [],
        "road_condition": road_condition or [],
    }
    map_path = tmp_path / "map.json"
    citizens_path = tmp_path / "citizens.json"
    map_path.write_text(json.dumps(city_map), encoding="utf-8")
    citizens_path.write_text(json.dumps({"citizens": citizens or []}), encoding="utf-8")
    return City.from_files(map_path, citizens_path, seed)


def canonical(city: City) -> str:
    return json.dumps(
        {"events": city.events(), "ledger": city.ledger(), "state": city.state()},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )


def edit(city: City, tmp_path: Path, change: Callable[[Json], None]) -> City:
    """Change the state of a city (not its cash) and load it back from a format 2 save file
    (CR5). The file's hash is the hash of the changed city, so `City.load` accepts it."""
    saved = {"events": city.events(), "ledger": city.ledger(), "state": city.state()}
    change(saved["state"])
    path = tmp_path / "edited.json"
    path.write_text(format_2_text(saved), encoding="utf-8")
    return City.load(path)


LEDGER_COLUMNS = ["day", "from", "to", "amount", "reason"]
EVENT_COLUMNS = ["day", "type", "citizen", "building", "row", "col", "amount"]


def format_2_text(saved: Json) -> str:
    """The format 2 save file (CR5) of a city given as {"events", "ledger", "state"}."""
    text = json.dumps(saved, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    file = {
        "format": 2,
        "hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "state": saved["state"],
        "ledger": {
            "columns": LEDGER_COLUMNS,
            "rows": [[e[k] for k in LEDGER_COLUMNS] for e in saved["ledger"]],
        },
        "events": {
            "columns": EVENT_COLUMNS,
            "rows": [[e[k] for k in EVENT_COLUMNS] for e in saved["events"]],
        },
    }
    return json.dumps(file, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def person(state: Json, cid: int) -> Json:
    return next(c for c in state["citizens"] if c["id"] == cid)


def business(state: Json, bid: int) -> Json:
    return next(b for b in state["businesses"] if b["id"] == bid)


def road(state: Json, row: int, col: int) -> Json:
    return next(r for r in state["roads"] if (r["row"], r["col"]) == (row, col))


def employ(state: Json, cid: int, bid: int, hired_day: int = 0) -> None:
    person(state, cid)["job"] = bid
    person(state, cid)["hired_day"] = hired_day


def set_stock(state: Json, bid: int, stock: int) -> None:
    """Give a business stock, counted as produced (factory) or bought (shop), so I5 holds."""
    record = business(state, bid)
    record["stock"] = stock
    record["produced" if record["type"] == "factory" else "bought"] = stock


def set_loan(state: Json, bid: int, principal: int, outstanding: int, next_due: int) -> None:
    """Give a business a loan record from its own bank (R31 as changed by CR2), on that bank's
    terms (4 instalments at bank 1, 6 at bank 2), and keep each bank's receivable equal to the
    sum of its loans (R34)."""
    record = business(state, bid)
    term = {1: 4, 2: 6}[record["bank"]]
    record["loan"] = {
        "principal": principal,
        "outstanding": outstanding,
        "installment": (principal + term - 1) // term,
        "next_due": next_due,
        "missed": 0,
        "bank": record["bank"],
    }
    loans = [b["loan"] for b in state["businesses"] if b["loan"] is not None]
    for bank in state["banks"]:
        bank["receivable"] = sum(x["outstanding"] for x in loans if x["bank"] == bank["id"])


def bank(state: Json, bank_id: int) -> Json:
    """One of the two bank records (CR2)."""
    return next(b for b in state["banks"] if b["id"] == bank_id)


def entries(city: City, day: int) -> list[tuple[str, str, int, str]]:
    """Ledger entries of one day as (from, to, amount, reason)."""
    return [
        (e["from"], e["to"], e["amount"], e["reason"]) for e in city.ledger() if e["day"] == day
    ]


def with_reason(city: City, reason: str) -> list[tuple[str, str, int]]:
    return [(e["from"], e["to"], e["amount"]) for e in city.ledger() if e["reason"] == reason]


def events_of(city: City, kind: str) -> list[Json]:
    return [e for e in city.events() if e["type"] == kind]


def draw(seed: int, day: int, kind: str, ident: int) -> int:
    """G7."""
    text = f"{seed}:{day}:{kind}:{ident}"
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest(), 16)


def seed_without_fire(days: int, ids: list[int], start: int = 0) -> int:
    """The lowest seed from `start` with no fire draw (R29) on days 1..days for these ids."""
    seed = start
    while any(draw(seed, d, "fire", i) % 120 == 0 for d in range(1, days + 1) for i in ids):
        seed += 1
    return seed
