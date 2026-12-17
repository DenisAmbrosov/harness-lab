"""Building a world from the input files (R1) and converting it to and from state() (R13, R41)."""

import json
import os
from typing import Any

from .bank import BANK_IDS, due_from_other, receivable
from .citizens import happiness_formula
from .citymap import ROAD
from .constants import BANK2_SHARE_PCT, PRICE_START, REVENUE_DAYS, ROAD_MAX
from .ledger import (
    BANK,
    OUTSIDE,
    TREASURY,
    EventLog,
    Ledger,
    bank_account,
    business_account,
    citizen_account,
)
from .model import ACTIVE, FACTORY, GOOD, SHOP, Business, Citizen, Loan, World
from .rent import first_rent_day
from .stages import BUSES, PAY_TAX, RENT_DEBT, TWO_BANKS

BUILDING_KINDS = {"H": "home", "S": SHOP, "F": FACTORY}

Json = dict[str, Any]


def read_json(path: str | os.PathLike[str]) -> Any:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


# --- R1: load from the map file and the citizens file ---


def world_from_files(
    map_path: str | os.PathLike[str],
    citizens_path: str | os.PathLike[str],
    seed: int,
    stage: int = 1,
) -> World:
    citizens = read_json(citizens_path)["citizens"]
    return world_from_data(read_json(map_path), citizens, seed, stage)


def world_from_data(
    city_map: Json, citizen_records: list[Json], seed: int, stage: int = 1
) -> World:
    """R1 on already parsed files (formats.md)."""
    rows, cols = city_map["rows"], city_map["cols"]
    tiles = [list(line) for line in city_map["tiles"]]
    world = World(
        day=0,
        seed=seed,
        rows=rows,
        cols=cols,
        tiles=tiles,
        roads=starting_roads(city_map),
        homes={},
        businesses={},
        citizens={},
        ledger=Ledger([], {}),
        events=EventLog([]),
        next_building_id=1,
        next_citizen_id=1,
        stage=stage,
    )
    number_buildings(world)  # R1.1, G3
    load_citizens(world, citizen_records)  # R1.3
    pay_opening_balances(world, city_map, citizen_records)  # R1.4
    for citizen in world.citizens.values():  # R1.5
        citizen.happiness = happiness_formula(world, citizen)
    return world


def starting_roads(city_map: Json) -> dict[tuple[int, int], int]:
    """R1.1: every road tile gets its condition from the map file, or ROAD_MAX."""
    roads: dict[tuple[int, int], int] = {}
    for row, line in enumerate(city_map["tiles"]):
        for col, char in enumerate(line):
            if char == ROAD:
                roads[(row, col)] = ROAD_MAX
    for item in city_map.get("road_condition", []):
        roads[(item["row"], item["col"])] = item["condition"]
    return roads


def number_buildings(world: World) -> None:
    """G3 and R1.2: ids 1, 2, 3, ... in reading order; shops and factories start fresh."""
    next_id = 1
    for row in range(world.rows):
        for col in range(world.cols):
            kind = BUILDING_KINDS.get(world.tiles[row][col])
            if kind is None:
                continue
            if kind == "home":
                world.homes[next_id] = (row, col)
            else:
                world.businesses[next_id] = new_business(next_id, kind, row, col)
            next_id += 1
    world.next_building_id = next_id  # R1.6


def new_business(business_id: int, kind: str, row: int, col: int) -> Business:
    """R1.2: active, stock 0, no loan, good credit, counters 0, seven zeros of revenue."""
    return Business(
        id=business_id,
        kind=kind,
        row=row,
        col=col,
        status=ACTIVE,
        stock=0,
        price=PRICE_START if kind == SHOP else None,
        fire_until=0,
        broke_days=0,
        credit=GOOD,
        produced=0,
        bought=0,
        sold=0,
        lost=0,
        revenue=[0] * REVENUE_DAYS,
        loan=None,
        bank=home_bank(business_id),
    )


def home_bank(business_id: int) -> int:
    """R1.2 (CR2): a business with an odd id is with bank 1, with an even id with bank 2."""
    return 1 if business_id % 2 == 1 else 2


def load_citizens(world: World, records: list[Json]) -> None:
    """R1.3: active, at home, jobless. R1.6: next_citizen_id is the highest id plus 1."""
    for record in sorted(records, key=lambda r: int(r["id"])):
        world.citizens[record["id"]] = Citizen(
            id=record["id"],
            status=ACTIVE,
            home=record["home"],
            job=None,
            hired_day=None,
            hunger=record["hunger"],
            happiness=0,
            commute=None,
            missed_rent=0,
            unhappy_days=0,
            rent_due=first_rent_day(0) if world.stage >= RENT_DEBT else None,  # R1.3 (CR1)
        )
    world.next_citizen_id = max(world.citizens, default=0) + 1


def pay_opening_balances(world: World, city_map: Json, records: list[Json]) -> None:
    """R1.4: from outside on day 0: treasury, bank, businesses by id, citizens by id."""
    ledger = world.ledger
    ledger.transfer(0, OUTSIDE, TREASURY, city_map["treasury_cash"], "opening")
    bank_cash: int = city_map["bank_cash"]
    if world.stage >= TWO_BANKS:  # R1.4 (CR2): bank 2 opens with a share, bank 1 with the rest
        second = bank_cash * BANK2_SHARE_PCT // 100
        ledger.transfer(0, OUTSIDE, bank_account(1), bank_cash - second, "opening")
        ledger.transfer(0, OUTSIDE, bank_account(2), second, "opening")
    else:
        ledger.transfer(0, OUTSIDE, BANK, bank_cash, "opening")
    single: dict[tuple[int, int], int] = {
        (i["row"], i["col"]): i["cash"] for i in city_map.get("business_cash", [])
    }
    for business_id in sorted(world.businesses):
        business = world.businesses[business_id]
        default: int = city_map["shop_cash" if business.kind == SHOP else "factory_cash"]
        cash = single.get(business.tile, default)
        ledger.transfer(0, OUTSIDE, business_account(business_id), cash, "opening")
    for record in sorted(records, key=lambda r: int(r["id"])):
        ledger.transfer(0, OUTSIDE, citizen_account(record["id"]), record["cash"], "opening")


# --- R13: state() ---


def state_of(world: World) -> Json:
    """Section 8: the whole city as a JSON-ready dict, lists in the documented order."""
    cash = world.ledger.cash
    state: Json = {
        "day": world.day,
        "seed": world.seed,
        "rows": world.rows,
        "cols": world.cols,
        "tiles": ["".join(line) for line in world.tiles],
        "roads": [
            {"row": r, "col": c, "condition": world.roads[(r, c)]} for r, c in sorted(world.roads)
        ],
        "homes": [
            {"id": i, "row": world.homes[i][0], "col": world.homes[i][1]}
            for i in sorted(world.homes)
        ],
        "businesses": [
            business_record(world, world.businesses[i]) for i in sorted(world.businesses)
        ],
        "citizens": [citizen_record(world, world.citizens[i]) for i in sorted(world.citizens)],
        "treasury": {"cash": cash(TREASURY)},
    }
    if world.stage >= TWO_BANKS:  # CR2
        state["banks"] = [
            {
                "id": bank_id,
                "cash": cash(bank_account(bank_id)),
                "receivable": receivable(world, bank_id),
                "due_from_bank": due_from_other(world, bank_id),
            }
            for bank_id in BANK_IDS
        ]
    else:
        state["bank"] = {"cash": cash(BANK), "receivable": receivable(world)}
    state["outside"] = {"cash": cash(OUTSIDE)}
    state["next_building_id"] = world.next_building_id
    state["next_citizen_id"] = world.next_citizen_id
    if world.stage >= BUSES:  # CR4
        state["bus_off_day"] = world.bus_off_day
    return state


def business_record(world: World, b: Business) -> Json:
    loan = None
    if b.loan is not None:
        loan = {
            "principal": b.loan.principal,
            "outstanding": b.loan.outstanding,
            "installment": b.loan.installment,
            "next_due": b.loan.next_due,
            "missed": b.loan.missed,
        }
        if world.stage >= TWO_BANKS:
            loan["bank"] = b.loan.bank
    record: Json = {
        "id": b.id,
        "type": b.kind,
        "row": b.row,
        "col": b.col,
        "status": b.status,
        "cash": world.ledger.cash(business_account(b.id)),
        "stock": b.stock,
        "price": b.price,
        "fire_until": b.fire_until,
        "broke_days": b.broke_days,
        "credit": b.credit,
        "produced": b.produced,
        "bought": b.bought,
        "sold": b.sold,
        "lost": b.lost,
        "revenue": list(b.revenue),
        "loan": loan,
    }
    if world.stage >= TWO_BANKS:
        record["bank"] = b.bank
    return record


def citizen_record(world: World, c: Citizen) -> Json:
    record: Json = {
        "id": c.id,
        "status": c.status,
        "home": c.home,
        "job": c.job,
        "hired_day": c.hired_day,
        "cash": world.ledger.cash(citizen_account(c.id)),
        "hunger": c.hunger,
        "happiness": c.happiness,
        "commute": c.commute,
    }
    if world.stage >= RENT_DEBT:  # CR1: missed_rent is gone
        record["rent_due"] = c.rent_due
        record["rent_debt"] = c.rent_debt
    else:
        record["missed_rent"] = c.missed_rent
    record["unhappy_days"] = c.unhappy_days
    if world.stage >= PAY_TAX:  # CR3
        record["week_gross"] = c.week_gross
        record["week_tax"] = c.week_tax
    if world.stage >= BUSES:  # CR4
        record["travel"] = c.travel
    return record


# --- R41: rebuild a world from state, ledger and events ---


def world_from_saved(saved: Json, stage: int = 1) -> World:
    """R41: state(), ledger() and events() together are the whole city. `saved` has the state
    of this stage."""
    state = saved["state"]
    balances = {TREASURY: state["treasury"]["cash"], OUTSIDE: state["outside"]["cash"]}
    interbank = 0
    if stage >= TWO_BANKS:
        first, second = state["banks"]
        balances[bank_account(1)], balances[bank_account(2)] = first["cash"], second["cash"]
        interbank = first["due_from_bank"] - second["due_from_bank"]
    else:
        balances[BANK] = state["bank"]["cash"]
    businesses: dict[int, Business] = {}
    for record in state["businesses"]:
        businesses[record["id"]] = business_from_record(record)
        balances[business_account(record["id"])] = record["cash"]
    citizens: dict[int, Citizen] = {}
    for record in state["citizens"]:
        citizens[record["id"]] = citizen_from_record(record)
        balances[citizen_account(record["id"])] = record["cash"]
    return World(
        day=state["day"],
        seed=state["seed"],
        rows=state["rows"],
        cols=state["cols"],
        tiles=[list(line) for line in state["tiles"]],
        roads={(r["row"], r["col"]): r["condition"] for r in state["roads"]},
        homes={h["id"]: (h["row"], h["col"]) for h in state["homes"]},
        businesses=businesses,
        citizens=citizens,
        ledger=Ledger([dict(e) for e in saved["ledger"]], balances),
        events=EventLog([dict(e) for e in saved["events"]]),
        next_building_id=state["next_building_id"],
        next_citizen_id=state["next_citizen_id"],
        stage=stage,
        interbank=interbank,
        bus_off_day=state.get("bus_off_day", 0),
    )


def business_from_record(record: Json) -> Business:
    loan_record = record["loan"]
    loan = None if loan_record is None else Loan(**loan_record)
    return Business(
        id=record["id"],
        kind=record["type"],
        row=record["row"],
        col=record["col"],
        status=record["status"],
        stock=record["stock"],
        price=record["price"],
        fire_until=record["fire_until"],
        broke_days=record["broke_days"],
        credit=record["credit"],
        produced=record["produced"],
        bought=record["bought"],
        sold=record["sold"],
        lost=record["lost"],
        revenue=list(record["revenue"]),
        loan=loan,
        bank=record.get("bank", 1),
    )


def citizen_from_record(record: Json) -> Citizen:
    """Keys a stage does not have keep the defaults of model.Citizen."""
    fields = {key: value for key, value in record.items() if key != "cash"}
    fields.setdefault("missed_rent", 0)
    return Citizen(**fields)
