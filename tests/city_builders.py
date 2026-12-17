"""Small hand-built cities for rule tests.

Most rule tests use SMALL_MAP:

    col  0 1 2
    row 0  H # S      home 1 at (0,0), shop 2 at (0,2), both with entrance (0,1)
    row 1  . # .
    row 2  F # H      factory 3 at (2,0), home 4 at (2,2), both with entrance (2,1)

So from home 1 the shop is 0 road tiles away and the factory 2.
"""

from pathlib import Path
from typing import Any

from city.ledger import business_account, citizen_account
from city.loading import world_from_data
from city.model import World

SPEC = Path(__file__).resolve().parent.parent / "spec"

SMALL_MAP = ["H#S", ".#.", "F#H"]
HOME_1, SHOP_2, FACTORY_3, HOME_4 = 1, 2, 3, 4


def citizen(cid: int, home: int, cash: int = 0, hunger: int = 0) -> dict[str, int]:
    return {"id": cid, "home": home, "cash": cash, "hunger": hunger}


def build(
    tiles: list[str],
    citizens: list[dict[str, int]] | None = None,
    *,
    seed: int = 0,
    treasury: int = 0,
    bank: int = 0,
    shop: int = 0,
    factory: int = 0,
    business_cash: list[dict[str, int]] | None = None,
    road_condition: list[dict[str, int]] | None = None,
    day: int = 1,
) -> World:
    """Load a city (R1) from in-memory files and move it to `day` without running any step."""
    city_map: dict[str, Any] = {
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
    world = world_from_data(city_map, citizens or [], seed)
    world.day = day
    return world


def cash_of_citizen(world: World, cid: int) -> int:
    return world.ledger.cash(citizen_account(cid))


def cash_of_business(world: World, bid: int) -> int:
    return world.ledger.cash(business_account(bid))


def entries_today(world: World) -> list[tuple[str, str, int, str]]:
    """Ledger entries of the current day as (from, to, amount, reason)."""
    return [
        (e["from"], e["to"], e["amount"], e["reason"])
        for e in world.ledger.entries
        if e["day"] == world.day
    ]


def event_types(world: World) -> list[str]:
    return [e["type"] for e in world.events.entries]


def employ(world: World, cid: int, business_id: int, hired_day: int = 1) -> None:
    world.citizens[cid].job = business_id
    world.citizens[cid].hired_day = hired_day
