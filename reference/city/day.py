"""Section 5: the order of the day. One line per step, nothing else. Steps 5a, 13a and 13b
come with change requests (stages.py)."""

from . import bank, businesses, citizens, pay, treasury
from .citymap import wear_roads
from .model import World
from .stages import BUSES, PAY_TAX, TWO_BANKS


def run_day(world: World) -> None:
    """G2: add 1 to the day, then run steps 1 to 23 in order."""
    world.day += 1
    world.trips = {}  # R26: trip counts start at 0 every day
    businesses.fire(world)  # 1   R29
    citizens.raise_hunger(world)  # 2   R4
    citizens.take_jobs(world)  # 3   R5, R23
    citizens.go_to_work(world)  # 4   R6, R27
    bank.collect_loan_payments(world)  # 5   R32, R33
    if world.stage >= TWO_BANKS:
        bank.settle_between_banks(world)  # 5a  R45 (CR2)
    bank.issue_loans(world)  # 6   R31
    businesses.produce(world)  # 7   R7
    businesses.set_prices(world)  # 8   R18
    businesses.restock_from_factories(world)  # 9   R8
    citizens.buy_meals(world)  # 10  R9, R15
    businesses.pay_wages(world)  # 11  R10, R14, R17
    businesses.cap_cash(world)  # 12  R20
    treasury.pay_benefits(world)  # 13  R21, R40
    if world.stage >= PAY_TAX:
        pay.end_tax_week(world)  # 13a R46 (CR3)
    if world.stage >= BUSES:
        treasury.pay_bus_cost(world)  # 13b R48 (CR4)
    citizens.collect_rent(world)  # 14  R11, R22
    businesses.spoil(world)  # 15  R19
    businesses.check_bankruptcy(world)  # 16  R35, R36
    wear_roads(world)  # 17  R26
    treasury.repair_one_road(world)  # 18  R28, R40
    treasury.build_one_home(world)  # 19  R39, R40
    citizens.update_happiness(world)  # 20  R24
    citizens.depart_unhappy(world)  # 21  R37
    citizens.admit_arrival(world)  # 22  R38
    businesses.shift_revenue(world)  # 23  R30
