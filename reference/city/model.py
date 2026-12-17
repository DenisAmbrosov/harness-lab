"""The things in the city and the words the rules use about them (G8, R23).

Cash is not stored here: it lives in the ledger (see ledger.py).
"""

from dataclasses import dataclass, field

from .constants import FACTORY_JOBS, HOME_CAPACITY, SHOP_JOBS
from .ledger import EventLog, Ledger

Tile = tuple[int, int]

SHOP = "shop"
FACTORY = "factory"
ACTIVE = "active"
BANKRUPT = "bankrupt"
DEPARTED = "departed"
GOOD = "good"
WATCH = "watch"  # CR2: one default so far
DEFAULTED = "defaulted"


@dataclass
class Loan:
    """R31: one loan of a business."""

    principal: int
    outstanding: int
    installment: int
    next_due: int
    missed: int
    bank: int = 1  # CR2: the bank that holds the loan


@dataclass
class Business:
    """A shop or a factory (R1.2)."""

    id: int
    kind: str
    row: int
    col: int
    status: str
    stock: int
    price: int | None
    fire_until: int
    broke_days: int
    credit: str
    produced: int
    bought: int
    sold: int
    lost: int
    revenue: list[int]
    loan: Loan | None
    bank: int = 1  # CR2: the bank the business borrows from

    @property
    def tile(self) -> Tile:
        return (self.row, self.col)


@dataclass
class Citizen:
    """A citizen (R1.3, R38)."""

    id: int
    status: str
    home: int | None
    job: int | None
    hired_day: int | None
    hunger: int
    happiness: int
    commute: int | None
    missed_rent: int
    unhappy_days: int
    rent_due: int | None = None  # CR1: day of the next rent
    rent_debt: int = 0  # CR1
    week_gross: int = 0  # CR3: gross wages of the current tax week
    week_tax: int = 0  # CR3: income tax withheld in the current tax week
    travel: str | None = None  # CR4: "walk", "bus" or None when not present


@dataclass
class World:
    """The whole city. `trips` and `bfs_cache` are working memory of one day, not state (R41)."""

    day: int
    seed: int
    rows: int
    cols: int
    tiles: list[list[str]]
    roads: dict[Tile, int]
    homes: dict[int, Tile]
    businesses: dict[int, Business]
    citizens: dict[int, Citizen]
    ledger: Ledger
    events: EventLog
    next_building_id: int
    next_citizen_id: int
    stage: int = 1  # stages.py: which change requests apply
    interbank: int = 0  # CR2: what bank 2 owes bank 1 (negative: bank 1 owes bank 2)
    bus_off_day: int = 0  # CR4: the buses do not run on this day
    trips: dict[Tile, int] = field(default_factory=dict)
    bfs_cache: dict[Tile, dict[Tile, Tile | None]] = field(default_factory=dict)


# --- G4: everything is handled in ascending id. These helpers return sorted lists. ---


def active_citizens(world: World) -> list[Citizen]:
    """G8: status active, by id."""
    return [world.citizens[i] for i in sorted(world.citizens) if world.citizens[i].status == ACTIVE]


def housed_citizens(world: World) -> list[Citizen]:
    """G8: active and with a home, by id."""
    return [c for c in active_citizens(world) if c.home is not None]


def active_businesses(world: World, kind: str | None = None) -> list[Business]:
    """G8: status active, by id, optionally only shops or only factories."""
    result = []
    for business_id in sorted(world.businesses):
        business = world.businesses[business_id]
        if business.status == ACTIVE and (kind is None or business.kind == kind):
            result.append(business)
    return result


def is_burning(world: World, business: Business) -> bool:
    """G8: burning on day D when active and fire_until >= D."""
    return business.status == ACTIVE and business.fire_until >= world.day


def workers_of(world: World, business: Business) -> list[Citizen]:
    """G8: the active citizens whose job is this business, by id."""
    return [c for c in active_citizens(world) if c.job == business.id]


def is_present(citizen: Citizen) -> bool:
    """G8 / R6: a worker is present today exactly when step 4 set a commute."""
    return citizen.job is not None and citizen.commute is not None


def present_workers_of(world: World, business: Business) -> list[Citizen]:
    return [c for c in workers_of(world, business) if is_present(c)]


def is_open_shop(world: World, business: Business) -> bool:
    """G8: a shop is open when active, not burning, and with at least one present worker."""
    return (
        business.kind == SHOP
        and business.status == ACTIVE
        and not is_burning(world, business)
        and len(present_workers_of(world, business)) > 0
    )


def job_places(business: Business) -> int:
    """R23: a shop has SHOP_JOBS places, a factory FACTORY_JOBS."""
    return SHOP_JOBS if business.kind == SHOP else FACTORY_JOBS


def residents_of(world: World, home_id: int) -> int:
    """Number of housed citizens in a home."""
    return sum(1 for c in active_citizens(world) if c.home == home_id)


def home_has_free_place(world: World, home_id: int) -> bool:
    """R23: a home has at most HOME_CAPACITY housed citizens."""
    return residents_of(world, home_id) < HOME_CAPACITY


def home_tile(world: World, citizen: Citizen) -> Tile:
    assert citizen.home is not None
    return world.homes[citizen.home]
