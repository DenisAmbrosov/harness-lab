"""R21, R28, R31-R34, R39, R40 on small hand-built cities (see city_builders)."""

from city import bank, treasury
from city.citymap import set_road_condition
from city.constants import HOME_COST, REPAIR_COST, ROAD_MAX
from city.model import Loan, World
from city_builders import (
    HOME_1,
    SHOP_2,
    SMALL_MAP,
    build,
    citizen,
    employ,
    entries_today,
    event_types,
)

# --- bank ---


def test_loan_issued_when_short_of_wages() -> None:  # R31
    world = build(SMALL_MAP, [citizen(1, HOME_1), citizen(2, HOME_1)], bank=100000, shop=1999)
    employ(world, 1, SHOP_2)
    employ(world, 2, SHOP_2)
    world.day = 3
    world.businesses[SHOP_2].revenue = [0, 0, 0, 0, 0, 2694, 943]
    bank.issue_loans(world)
    assert entries_today(world) == [("bank", "b2", 10911, "loan")]
    assert world.businesses[SHOP_2].loan == Loan(10911, 10911, 2728, 10, 0)
    assert bank.receivable(world) == 10911


def one_worker_shop(cash: int, revenue: list[int], credit: str = "good") -> World:
    world = build(SMALL_MAP, [citizen(1, HOME_1)], bank=100000, shop=cash)
    employ(world, 1, SHOP_2)
    world.businesses[SHOP_2].revenue = revenue
    world.businesses[SHOP_2].credit = credit
    bank.issue_loans(world)
    return world


def test_no_loan_without_need_revenue_or_credit() -> None:  # R31
    not_short = one_worker_shop(1000, [1000] * 7)  # 1000 is not below 1000 * 1 worker
    defaulted = one_worker_shop(999, [1000] * 7, credit="defaulted")
    too_small = one_worker_shop(999, [0] * 6 + [333])  # 3 * 333 = 999 < LOAN_MIN
    for world in (not_short, defaulted, too_small):
        assert world.businesses[SHOP_2].loan is None
    assert one_worker_shop(999, [0] * 6 + [334]).businesses[SHOP_2].loan is not None


def test_loan_amount_capped_by_bank_cash() -> None:  # R31.4
    world = build(SMALL_MAP, [citizen(1, HOME_1)], bank=1500)
    employ(world, 1, SHOP_2)
    world.businesses[SHOP_2].revenue = [1000] * 7
    bank.issue_loans(world)
    assert world.events.entries[-1]["amount"] == 1500


def test_payment_example_from_r32() -> None:  # R32
    world = build(SMALL_MAP, shop=20000, day=10)
    world.businesses[SHOP_2].loan = Loan(10911, 10911, 2728, 10, 0)
    bank.collect_loan_payments(world)
    assert entries_today(world) == [
        ("b2", "bank", 2728, "loan_principal"),
        ("b2", "bank", 109, "loan_interest"),
    ]
    assert world.businesses[SHOP_2].loan == Loan(10911, 8183, 2728, 17, 0)


def test_last_payment_repays_the_loan() -> None:  # R32
    world = build(SMALL_MAP, shop=5000, day=31)
    world.businesses[SHOP_2].loan = Loan(10911, 2727, 2728, 31, 0)
    bank.collect_loan_payments(world)
    assert entries_today(world)[0] == ("b2", "bank", 2727, "loan_principal")
    assert world.businesses[SHOP_2].loan is None
    assert event_types(world) == ["loan_repaid"]


def test_two_misses_default_with_seizure_and_write_off() -> None:  # R33
    world = build(SMALL_MAP, shop=500, day=10)
    world.businesses[SHOP_2].loan = Loan(4000, 4000, 1000, 10, 0)
    bank.collect_loan_payments(world)
    assert world.businesses[SHOP_2].loan == Loan(4000, 4000, 1000, 17, 1)
    world.day = 17
    bank.collect_loan_payments(world)
    assert entries_today(world) == [("b2", "bank", 500, "loan_seizure")]
    assert event_types(world) == ["loan_payment_missed", "loan_payment_missed", "loan_default"]
    assert world.events.entries[0]["amount"] == 1040  # due = 1000 + 40 interest
    assert world.events.entries[-1]["amount"] == 3500
    assert world.businesses[SHOP_2].credit == "defaulted"
    assert world.businesses[SHOP_2].loan is None


# --- treasury ---


def test_benefits_stop_when_treasury_runs_short() -> None:  # R21, R40
    people = [citizen(1, HOME_1), citizen(2, HOME_1), citizen(3, HOME_1)]
    world = build(SMALL_MAP, people, treasury=1700)
    employ(world, 2, SHOP_2)  # has a job: no benefit
    treasury.pay_benefits(world)
    assert entries_today(world) == [
        ("treasury", "c1", 800, "benefit"),
        ("treasury", "c3", 800, "benefit"),
    ]
    world.ledger.entries.clear()
    treasury.pay_benefits(world)  # 100 left
    assert entries_today(world) == []


def test_repair_takes_lowest_condition_then_lowest_tile() -> None:  # R28
    roads = [{"row": 1, "col": 1, "condition": 5}, {"row": 2, "col": 1, "condition": 5}]
    world = build(SMALL_MAP, treasury=REPAIR_COST, road_condition=roads)
    treasury.repair_one_road(world)
    assert world.roads[(1, 1)] == ROAD_MAX
    assert world.roads[(2, 1)] == 5
    assert entries_today(world) == [("treasury", "outside", REPAIR_COST, "road_repair")]
    treasury.repair_one_road(world)  # treasury is empty now
    assert world.roads[(2, 1)] == 5


def test_closed_road_is_repaired_and_opens() -> None:  # R28
    world = build(SMALL_MAP, treasury=REPAIR_COST)
    set_road_condition(world, (0, 1), 0)
    treasury.repair_one_road(world)
    assert world.roads[(0, 1)] == ROAD_MAX
    assert world.events.entries[-1]["row"] == 0


def test_home_built_on_lowest_site_when_homes_nearly_full() -> None:  # R39
    people = [citizen(i, 1 if i <= 4 else 4) for i in range(1, 9)]
    world = build(SMALL_MAP, people, treasury=HOME_COST)
    treasury.build_one_home(world)
    assert world.homes[5] == (1, 0)  # (1,0) is the first empty tile next to an open road
    assert world.tiles[1][0] == "H"
    assert world.next_building_id == 6
    assert entries_today(world) == [("treasury", "outside", HOME_COST, "build_home")]
    assert world.events.entries[-1]["building"] == 5


def test_no_home_while_places_are_free() -> None:  # R39.1
    people = [citizen(i, 1 if i <= 4 else 4) for i in range(1, 8)]  # 1 free of 8 = 12.5 %
    world = build(SMALL_MAP, people, treasury=HOME_COST)
    treasury.build_one_home(world)
    assert len(world.homes) == 2
