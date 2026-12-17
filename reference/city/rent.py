"""CR1: rent on a lease day, part payments, rent debt, eviction by debt (R11, R22, R43)."""

from .citymap import park_near
from .constants import (
    EVICT_DEBT,
    LATE_FEE_PCT,
    PARK_RADIUS,
    PARK_RENT_EXTRA,
    RENT,
    RENT_PERIOD,
    RENT_RESERVE,
)
from .ledger import TREASURY, citizen_account
from .model import Citizen, World, active_citizens, housed_citizens


def rent_of(world: World, home_id: int) -> int:
    """R11: a home with a park within PARK_RADIUS costs PARK_RENT_EXTRA more."""
    near_park = park_near(world, world.homes[home_id], PARK_RADIUS)
    return RENT + (PARK_RENT_EXTRA if near_park else 0)


def first_rent_day(day: int) -> int:
    """R1.3, R38: the first rent is due RENT_PERIOD days after moving in."""
    return day + RENT_PERIOD


def collect(world: World) -> None:
    """Step 14, every day: rent of the tenants whose rent is due, then debts of the homeless."""
    for citizen in housed_citizens(world):
        if citizen.rent_due == world.day:
            pay_rent(world, citizen)
    for citizen in active_citizens(world):  # R43, a citizen evicted just now included
        if citizen.home is None and citizen.rent_debt > 0:
            pay_arrears(world, citizen)


def pay_rent(world: World, citizen: Citizen) -> None:
    """R11: pay what the cash above RENT_RESERVE covers, old debt first."""
    assert citizen.home is not None
    account = citizen_account(citizen.id)
    owed = rent_of(world, citizen.home) + citizen.rent_debt
    paid = min(owed, max(0, world.ledger.cash(account) - RENT_RESERVE))
    arrears = min(paid, citizen.rent_debt)
    world.ledger.transfer(world.day, account, TREASURY, arrears, "rent_arrears")
    world.ledger.transfer(world.day, account, TREASURY, paid - arrears, "rent")
    citizen.rent_debt = owed - paid
    citizen.rent_due = world.day + RENT_PERIOD
    if citizen.rent_debt > 0:
        miss_rent(world, citizen)


def miss_rent(world: World, citizen: Citizen) -> None:
    """R22: a late fee on what is still owed; above EVICT_DEBT the tenant is evicted."""
    home = citizen.home
    citizen.rent_debt += citizen.rent_debt * LATE_FEE_PCT // 100
    debt = citizen.rent_debt
    world.events.add(world.day, "rent_missed", citizen=citizen.id, building=home, amount=debt)
    if debt > EVICT_DEBT:
        world.events.add(world.day, "evicted", citizen=citizen.id, building=home, amount=debt)
        citizen.home = None  # commute and travel stay, as in the first R22
        citizen.job = None
        citizen.hired_day = None
        citizen.rent_due = None


def pay_arrears(world: World, citizen: Citizen) -> int:
    """R43 (and R37): pay as much of the rent debt as the cash covers. Returns what is left."""
    account = citizen_account(citizen.id)
    paid = min(world.ledger.cash(account), citizen.rent_debt)
    world.ledger.transfer(world.day, account, TREASURY, paid, "rent_arrears")
    citizen.rent_debt -= paid
    return citizen.rent_debt
