"""Held-out rule scenarios as data, run on any engine through the contract only.

A scenario is a small city (map, citizens, opening cash), optional edits of the saved state
(loaded back with `City.load`), a number of days, and selectors: the fields the rule touches.
`generate_fixtures.py` runs every scenario on the reference engine and stores the selected
values; `test_heldout_rules.py` runs it on the engine under test and compares.

Edits (applied to state(), never to cash, so the ledger always matches):
    ("day", n)                          state day
    ("c", id, {field: value})           citizen fields
    ("b", id, {field: value})           business fields
    ("job", cid, bid, hired_day)        job and hired_day
    ("stock", bid, n)                   stock, counted as produced (factory) or bought (shop)
    ("loan", bid, principal, outstanding, next_due, missed)   loan record and receivable; from
                                        CR2 the loan is with the business's bank, on its terms
    ("road", row, col, condition)
    ("top", {key: value})               top-level keys of the state (e.g. bus_off_day)

Selectors:
    "c3.hunger", "b2.loan"              one field of a citizen or business ("c3" for the record)
    "treasury", "bank", "outside", "tiles", "homes", "roads", "businesses", "next_ids"
    "banks", "bus_off_day", "citizens"  top-level keys added by change requests
    "state"                             the whole state
    "all_ledger"                        the whole ledger, opening balances included
    "ledger" / "ledger:<reason>"        entries after the setup (all, or of one reason)
    "events" / "events:<type>"          events after the setup
    "hash"                              state_hash()
    "twice_same"                        (mode "twice") both runs gave the same hash every day
    "save_is_hash"                      SHA-256 of the save file equals state_hash()
    "save_sha"                          (mode "resume") SHA-256 of the save file
    "loaded_hash"                       (mode "v1") state_hash() right after loading

Modes: "plain" runs `days`. "twice" runs two cities side by side. "resume" saves at
`resume_at`, loads and goes on. "v1" (CR5) is set up and run to `resume_at` by the reference
engine under the first rules; its format 1 save file (a fixture) is loaded by the engine under
test and run for the remaining days.

`stage` is the stage that introduced the scenario (1, or k+1 for change request k). It runs at
every stage from there to `last_stage`.
"""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

Json = dict[str, Any]
Edit = tuple[Any, ...]
LOAN_TERMS = {1: 4, 2: 6}  # CR2: instalments of a loan from bank 1 and bank 2


@dataclass(frozen=True)
class Scenario:
    id: str
    tier: int
    rule: str
    tiles: tuple[str, ...]
    check: tuple[str, ...]
    citizens: tuple[tuple[int, int, int, int], ...] = ()  # (id, home, cash, hunger)
    money: tuple[tuple[str, int], ...] = ()  # treasury, bank, shop, factory
    business_cash: tuple[tuple[int, int, int], ...] = ()  # (row, col, cash)
    road_condition: tuple[tuple[int, int, int], ...] = ()  # (row, col, condition)
    edits: tuple[Edit, ...] = ()
    seed: int = 0
    days: int = 1
    mode: str = "plain"  # plain, twice, resume, v1
    resume_at: int = 0
    require: tuple[str, ...] = field(
        default=()
    )  # selectors that must be non-empty on the reference
    stage: int = 1  # the stage that introduced it
    last_stage: int = 99  # the last stage it applies to


def write_inputs(sc: Scenario, folder: Path) -> tuple[Path, Path]:
    money = dict(sc.money)
    city_map = {
        "rows": len(sc.tiles),
        "cols": len(sc.tiles[0]),
        "tiles": list(sc.tiles),
        "treasury_cash": money.get("treasury", 0),
        "bank_cash": money.get("bank", 0),
        "shop_cash": money.get("shop", 0),
        "factory_cash": money.get("factory", 0),
        "business_cash": [{"row": r, "col": c, "cash": v} for r, c, v in sc.business_cash],
        "road_condition": [{"row": r, "col": c, "condition": v} for r, c, v in sc.road_condition],
    }
    people = [{"id": i, "home": h, "cash": m, "hunger": g} for i, h, m, g in sc.citizens]
    map_path, citizens_path = folder / "map.json", folder / "citizens.json"
    map_path.write_text(json.dumps(city_map), encoding="utf-8")
    citizens_path.write_text(json.dumps({"citizens": people}), encoding="utf-8")
    return map_path, citizens_path


def canonical(saved: Json) -> str:
    return json.dumps(saved, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def save_text(saved: Json, save_format: int) -> str:
    """The save file of a city given as {"events", "ledger", "state"}: the canonical text, or
    from CR5 the format 2 file with the hash of that text."""
    if save_format == 1:
        return canonical(saved)
    ledger_columns = ["day", "from", "to", "amount", "reason"]
    event_columns = ["day", "type", "citizen", "building", "row", "col", "amount"]
    return canonical(
        {
            "format": 2,
            "hash": hashlib.sha256(canonical(saved).encode("utf-8")).hexdigest(),
            "state": saved["state"],
            "ledger": {
                "columns": ledger_columns,
                "rows": [[e[k] for k in ledger_columns] for e in saved["ledger"]],
            },
            "events": {
                "columns": event_columns,
                "rows": [[e[k] for k in event_columns] for e in saved["events"]],
            },
        }
    )


def _record(state: Json, kind: str, ident: int) -> Json:
    key = "citizens" if kind == "c" else "businesses"
    return next(r for r in state[key] if r["id"] == ident)


def _known(record: Json, changes: Json) -> None:
    """An edit may only change keys the state already has. A scenario that edits a key which a
    change request removed does not apply from that stage on (KeyError)."""
    missing = [key for key in changes if key not in record]
    if missing:
        raise KeyError(f"edit of unknown key {missing[0]!r}")


def apply_edit(state: Json, edit: Edit) -> None:
    op = edit[0]
    if op == "day":
        state["day"] = edit[1]
    elif op in ("c", "b"):
        record = _record(state, op, edit[1])
        _known(record, edit[2])
        record.update(edit[2])
    elif op == "job":
        _record(state, "c", edit[1]).update(job=edit[2], hired_day=edit[3])
    elif op == "stock":
        record = _record(state, "b", edit[1])
        record["stock"] = edit[2]
        record["produced" if record["type"] == "factory" else "bought"] = edit[2]
    elif op == "loan":
        _, bid, principal, outstanding, next_due, missed = edit
        business = _record(state, "b", bid)
        term = LOAN_TERMS[business["bank"]] if "banks" in state else 4
        business["loan"] = {
            "principal": principal,
            "outstanding": outstanding,
            "installment": (principal + term - 1) // term,
            "next_due": next_due,
            "missed": missed,
        }
        loans = [b["loan"] for b in state["businesses"] if b["loan"] is not None]
        if "banks" in state:  # CR2: the loan is with the business's bank
            business["loan"]["bank"] = business["bank"]
            for bank in state["banks"]:
                held = [loan for loan in loans if loan["bank"] == bank["id"]]
                bank["receivable"] = sum(loan["outstanding"] for loan in held)
        else:
            state["bank"]["receivable"] = sum(loan["outstanding"] for loan in loans)
    elif op == "top":
        _known(state, edit[1])
        state.update(edit[1])
    elif op == "road":
        road = next(r for r in state["roads"] if (r["row"], r["col"]) == (edit[1], edit[2]))
        road["condition"] = edit[3]
    else:
        raise ValueError(f"unknown edit {edit!r}")


class Run:
    """The result of one scenario: the final city plus what the selectors need."""

    def __init__(self, city: Any, setup_ledger: int, setup_events: int, extra: Json) -> None:
        self.state = city.state()
        self.all_ledger = city.ledger()
        self.ledger = self.all_ledger[setup_ledger:]
        self.events = city.events()[setup_events:]
        self.hash = city.state_hash()
        self.extra = extra


def v1_save_text(first_release: Any, sc: Scenario, folder: Path) -> str:
    """Mode "v1": the format 1 save file of the scenario's city at `resume_at`, written by an
    engine under the first rules (the reference at stage 1, see generate_fixtures.py)."""
    folder.mkdir(parents=True, exist_ok=True)
    map_path, citizens_path = write_inputs(sc, folder)
    city = first_release.from_files(map_path, citizens_path, sc.seed, stage=1)
    if sc.edits:
        saved = {"events": city.events(), "ledger": city.ledger(), "state": city.state()}
        for edit in sc.edits:
            apply_edit(saved["state"], edit)
        path = folder / "edited_v1.json"
        path.write_text(canonical(saved), encoding="utf-8")
        city = first_release.load(path, stage=1)
    city.step(sc.resume_at)
    return canonical({"events": city.events(), "ledger": city.ledger(), "state": city.state()})


def run_scenario(
    city_class: Any, sc: Scenario, folder: Path, v1_text: str | None = None, save_format: int = 1
) -> Run:
    """save_format: the format `City.load` reads at this stage for an edited city (2 from CR5)."""
    folder.mkdir(parents=True, exist_ok=True)
    if sc.mode == "v1":
        assert v1_text is not None, f"{sc.id}: mode v1 needs the stored format 1 save"
        path = folder / "save_v1.json"
        path.write_text(v1_text, encoding="utf-8")
        city = city_class.load(path)
        extra_v1: Json = {"loaded_hash": city.state_hash()}
        setup_ledger, setup_events = len(city.ledger()), len(city.events())
        city.step(sc.days - sc.resume_at)
        return Run(city, setup_ledger, setup_events, extra_v1)
    map_path, citizens_path = write_inputs(sc, folder)

    def start() -> Any:
        city = city_class.from_files(map_path, citizens_path, sc.seed)
        if sc.edits:
            saved = {"events": city.events(), "ledger": city.ledger(), "state": city.state()}
            for edit in sc.edits:
                apply_edit(saved["state"], edit)
            path = folder / "edited.json"
            path.write_text(save_text(saved, save_format), encoding="utf-8")
            city = city_class.load(path)
        return city

    city = start()
    setup_ledger, setup_events = len(city.ledger()), len(city.events())
    extra: Json = {}
    if sc.mode == "plain":
        city.step(sc.days)
    elif sc.mode == "twice":
        other = start()
        same = True
        for _ in range(sc.days):
            city.step()
            other.step()
            same = same and city.state_hash() == other.state_hash()
        extra["twice_same"] = same
    elif sc.mode == "resume":
        city.step(sc.resume_at)
        path = folder / "save.json"
        city.save(path)
        extra["save_sha"] = hashlib.sha256(path.read_bytes()).hexdigest()
        extra["save_is_hash"] = extra["save_sha"] == city.state_hash()
        city = city_class.load(path)
        city.step(sc.days - sc.resume_at)
    else:
        raise ValueError(sc.mode)
    return Run(city, setup_ledger, setup_events, extra)


TOP_LEVEL = (
    "treasury", "bank", "outside", "tiles", "homes", "roads", "businesses", "citizens", "banks",
    "bus_off_day",
)  # fmt: skip


def select(run: Run, selector: str) -> Any:
    state = run.state
    if selector in run.extra:
        return run.extra[selector]
    if selector == "hash":
        return run.hash
    if selector == "state":
        return state
    if selector == "all_ledger":
        return run.all_ledger
    if selector == "bank" and "bank" not in state:  # CR2: the one bank became two
        return state["banks"]
    if selector in TOP_LEVEL:
        return state[selector]
    if selector == "next_ids":
        return [state["next_building_id"], state["next_citizen_id"]]
    if selector.startswith("ledger"):
        _, _, reason = selector.partition(":")
        return [e for e in run.ledger if not reason or e["reason"] == reason]
    if selector.startswith("events"):
        _, _, kind = selector.partition(":")
        return [e for e in run.events if not kind or e["type"] == kind]
    if selector[0] in "cb" and selector[1].isdigit():
        name, _, fieldname = selector.partition(".")
        record = _record(state, name[0], int(name[1:]))
        return record if not fieldname else record[fieldname]
    raise ValueError(f"unknown selector {selector!r}")
