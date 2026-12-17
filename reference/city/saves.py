"""CR5: save format 2, and loading a format 1 save of the first release (R41, R49)."""

import copy
import json
from typing import Any

from .constants import (
    PARK_RADIUS,
    PARK_RENT_EXTRA,
    RENT,
    RENT_PERIOD,
    TAX_WEEK,
)
from .loading import home_bank

Json = dict[str, Any]

FORMAT = 2
LEDGER_COLUMNS = ["day", "from", "to", "amount", "reason"]
EVENT_COLUMNS = ["day", "type", "citizen", "building", "row", "col", "amount"]


def dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def table(columns: list[str], items: list[Json]) -> Json:
    return {"columns": columns, "rows": [[item[key] for key in columns] for item in items]}


def items_of(part: Json) -> list[Json]:
    columns = part["columns"]
    return [dict(zip(columns, row, strict=True)) for row in part["rows"]]


def text_v2(city_hash: str, state: Json, ledger: list[Json], events: list[Json]) -> str:
    """R41 (CR5): the bytes of a format 2 save file."""
    return dumps(
        {
            "format": FORMAT,
            "hash": city_hash,
            "state": state,
            "ledger": table(LEDGER_COLUMNS, ledger),
            "events": table(EVENT_COLUMNS, events),
        }
    )


def read(saved: Any) -> tuple[Json, str | None]:
    """A parsed save file as {"state", "ledger", "events"} in today's shape, plus the hash a
    format 2 file states (None for a converted format 1 file)."""
    if not isinstance(saved, dict):
        raise ValueError("a save file is a JSON object")
    if "format" not in saved:
        return convert_v1(saved), None
    if saved["format"] != FORMAT:
        raise ValueError(f"unknown save format {saved['format']!r}")
    city = {
        "state": saved["state"],
        "ledger": items_of(saved["ledger"]),
        "events": items_of(saved["events"]),
    }
    return city, saved["hash"]


# --- R49: a format 1 save becomes a city under today's rules ---


def convert_v1(saved: Json) -> Json:
    state = copy.deepcopy(saved["state"])
    ledger = [rename_bank(entry) for entry in saved["ledger"]]
    day = state["day"]
    week = week_so_far(ledger, day)
    parks = [
        (row, col)
        for row, line in enumerate(state["tiles"])
        for col, char in enumerate(line)
        if char == "P"
    ]
    homes = {home["id"]: (home["row"], home["col"]) for home in state["homes"]}
    for citizen in state["citizens"]:
        missed = citizen.pop("missed_rent")
        housed = citizen["status"] == "active" and citizen["home"] is not None
        citizen["rent_due"] = (day // RENT_PERIOD + 1) * RENT_PERIOD if housed else None
        citizen["rent_debt"] = missed * rent_at(homes[citizen["home"]], parks) if housed else 0
        citizen["week_gross"], citizen["week_tax"] = week.get(citizen["id"], (0, 0))
        citizen["travel"] = None if citizen["commute"] is None else "walk"
    for business in state["businesses"]:
        business["bank"] = home_bank(business["id"])
        if business["loan"] is not None:
            business["loan"]["bank"] = 1  # the one old bank is bank 1
    old_bank = state.pop("bank")
    state["banks"] = [
        {
            "id": 1,
            "cash": old_bank["cash"],
            "receivable": old_bank["receivable"],
            "due_from_bank": 0,
        },
        {"id": 2, "cash": 0, "receivable": 0, "due_from_bank": 0},
    ]
    state["bus_off_day"] = 0
    return {"state": state, "ledger": ledger, "events": [dict(e) for e in saved["events"]]}


def rename_bank(entry: Json) -> Json:
    """The account `bank` of a format 1 ledger is `bank1`."""
    renamed = dict(entry)
    for side in ("from", "to"):
        if renamed[side] == "bank":
            renamed[side] = "bank1"
    return renamed


def rent_at(home: tuple[int, int], parks: list[tuple[int, int]]) -> int:
    """R11 (CR1) on a saved map: the rent of a home tile."""
    near = any(abs(home[0] - r) + abs(home[1] - c) <= PARK_RADIUS for r, c in parks)
    return RENT + (PARK_RENT_EXTRA if near else 0)


def week_so_far(ledger: list[Json], day: int) -> dict[int, tuple[int, int]]:
    """Per citizen id: (gross wages, income tax) of the tax week that `day` is in, read from the
    ledger. A `wage` entry is the net pay; its tax is the `income_tax` entry right after it from
    the same business on the same day, if there is one. Empty on the last day of a tax week."""
    if day % TAX_WEEK == 0:
        return {}
    first_day = day - day % TAX_WEEK + 1
    week: dict[int, tuple[int, int]] = {}
    for index, entry in enumerate(ledger):
        if entry["reason"] != "wage" or entry["day"] < first_day:
            continue
        tax = 0
        if index + 1 < len(ledger):
            after = ledger[index + 1]
            same = after["from"] == entry["from"] and after["day"] == entry["day"]
            if after["reason"] == "income_tax" and same:
                tax = after["amount"]
        citizen_id = int(entry["to"][1:])
        gross, taxes = week.get(citizen_id, (0, 0))
        week[citizen_id] = (gross + entry["amount"] + tax, taxes + tax)
    return week
