"""CR3 and CR4: what a worker earns today and the income tax on it (R10, R14, R46, R47)."""

from .constants import (
    INCOME_TAX_PCT,
    LATE_ABOVE,
    LATE_PCT,
    RAISE_EVERY,
    RAISE_MAX_STEPS,
    RAISE_STEP,
    REFUND_BELOW,
    TAX_BAND_1,
    TAX_BAND_2,
    TAX_PCT_1,
    TAX_PCT_2,
    TAX_PCT_3,
    TAX_WEEK,
    WAGE,
)
from .ledger import TREASURY, citizen_account
from .model import Citizen, World, active_citizens
from .stages import BUSES, PAY_TAX


def full_wage(world: World, worker: Citizen) -> int:
    """R10 (CR3): WAGE plus RAISE_STEP for every RAISE_EVERY days in the current job."""
    if world.stage < PAY_TAX:
        return WAGE
    assert worker.hired_day is not None
    steps = min(RAISE_MAX_STEPS, (world.day - worker.hired_day) // RAISE_EVERY)
    return WAGE + RAISE_STEP * steps


def is_late(world: World, worker: Citizen) -> bool:
    """R47 (CR4): a present worker whose commute took longer than LATE_ABOVE."""
    return world.stage >= BUSES and worker.commute is not None and worker.commute > LATE_ABOVE


def wage_today(world: World, worker: Citizen) -> int:
    """The gross wage a present worker is owed today: the full wage, less the late cut."""
    wage = full_wage(world, worker)
    if is_late(world, worker):
        wage -= wage * LATE_PCT // 100
    return wage


def tax_to_date(gross: int) -> int:
    """R14 (CR3): the tax on a week's gross so far. Each band is floored on its own."""
    band_1 = min(gross, TAX_BAND_1)
    band_2 = max(0, min(gross, TAX_BAND_2) - TAX_BAND_1)
    band_3 = max(0, gross - TAX_BAND_2)
    return band_1 * TAX_PCT_1 // 100 + band_2 * TAX_PCT_2 // 100 + band_3 * TAX_PCT_3 // 100


def withhold(world: World, worker: Citizen, gross: int) -> int:
    """R14: the tax on one gross wage. From CR3 it depends on the week so far."""
    if world.stage < PAY_TAX:
        return gross * INCOME_TAX_PCT // 100
    tax = tax_to_date(worker.week_gross + gross) - tax_to_date(worker.week_gross)
    worker.week_gross += gross
    worker.week_tax += tax
    return tax


def end_tax_week(world: World) -> None:
    """R46, step 13a on the last day of a tax week: refund low earners, then start a new week."""
    if world.day % TAX_WEEK != 0:
        return
    for citizen in active_citizens(world):
        refund = citizen.week_tax
        low = citizen.week_gross < REFUND_BELOW
        if refund > 0 and low and world.ledger.cash(TREASURY) >= refund:  # R40
            world.ledger.transfer(
                world.day, TREASURY, citizen_account(citizen.id), refund, "tax_refund"
            )
        citizen.week_gross = 0
        citizen.week_tax = 0
