"""The treasury spends: benefits, one road repair, one new home (R21, R28, R39, R40).

R40: each payment is made only if the treasury holds the full amount at that moment.
"""

from .citymap import EMPTY, HOME, adjacent_open_roads, set_road_condition
from .constants import (
    BENEFIT,
    BUILD_BELOW_PCT,
    BUS_DAY_COST,
    HOME_CAPACITY,
    HOME_COST,
    REPAIR_BELOW,
    REPAIR_COST,
    ROAD_MAX,
)
from .ledger import OUTSIDE, TREASURY, citizen_account
from .model import Tile, World, active_citizens, housed_citizens


def pay_benefits(world: World) -> None:
    """R21, step 13: each housed jobless citizen gets BENEFIT while the treasury can pay it."""
    for citizen in housed_citizens(world):
        if citizen.job is not None:
            continue
        if world.ledger.cash(TREASURY) >= BENEFIT:  # R40
            world.ledger.transfer(
                world.day, TREASURY, citizen_account(citizen.id), BENEFIT, "benefit"
            )


def pay_bus_cost(world: World) -> None:
    """R48 (CR4), step 13b: a day with a bus ride costs the treasury BUS_DAY_COST. If it cannot
    pay, the buses do not run tomorrow."""
    if not any(citizen.travel == "bus" for citizen in active_citizens(world)):
        return
    if world.ledger.cash(TREASURY) >= BUS_DAY_COST:  # R40
        world.ledger.transfer(world.day, TREASURY, OUTSIDE, BUS_DAY_COST, "bus_cost")
    else:
        world.bus_off_day = world.day + 1
        world.events.add(world.day, "bus_suspended")


def repair_one_road(world: World) -> None:
    """R28, step 18: repair the worst road tile below REPAIR_BELOW, if the treasury can pay."""
    candidates = [tile for tile, condition in world.roads.items() if condition < REPAIR_BELOW]
    if not candidates or world.ledger.cash(TREASURY) < REPAIR_COST:  # R40
        return
    worst = min(candidates, key=lambda tile: (world.roads[tile], tile))
    world.ledger.transfer(world.day, TREASURY, OUTSIDE, REPAIR_COST, "road_repair")
    set_road_condition(world, worst, ROAD_MAX)
    row, col = worst
    world.events.add(world.day, "road_repaired", row=row, col=col, amount=REPAIR_COST)


def needs_more_homes(world: World) -> bool:
    """R39.1: free home places are below BUILD_BELOW_PCT percent of all places."""
    places = HOME_CAPACITY * len(world.homes)
    free = places - len(housed_citizens(world))
    return free * 100 < BUILD_BELOW_PCT * places


def building_site(world: World) -> Tile | None:
    """R39.3: the empty tile with an adjacent open road and the lowest (row, col)."""
    for row in range(world.rows):
        for col in range(world.cols):
            if world.tiles[row][col] == EMPTY and adjacent_open_roads(world, (row, col)):
                return (row, col)
    return None


def build_one_home(world: World) -> None:
    """R39, step 19: the treasury builds one empty home when homes are nearly full."""
    if not needs_more_homes(world) or world.ledger.cash(TREASURY) < HOME_COST:  # R40
        return
    site = building_site(world)
    if site is None:
        return
    world.ledger.transfer(world.day, TREASURY, OUTSIDE, HOME_COST, "build_home")
    row, col = site
    home_id = world.next_building_id
    world.next_building_id += 1
    world.tiles[row][col] = HOME
    world.homes[home_id] = site
    world.events.add(world.day, "home_built", building=home_id, row=row, col=col, amount=HOME_COST)
