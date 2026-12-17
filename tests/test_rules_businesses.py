"""R7, R8, R10, R14, R17-R20, R29, R30, R35, R36 on small hand-built cities (see city_builders)."""

from city import businesses, citizens
from city.chance import draw
from city.constants import FIRE_ODDS
from city.model import Loan
from city_builders import (
    FACTORY_3,
    HOME_1,
    HOME_4,
    SHOP_2,
    SMALL_MAP,
    build,
    cash_of_business,
    citizen,
    employ,
    entries_today,
    event_types,
)


def first_seed_with_fire(day: int, business_id: int) -> int:
    return next(s for s in range(100000) if draw(s, day, "fire", business_id) % FIRE_ODDS == 0)


def test_fire_starts_on_draw_and_ends_the_day_after() -> None:  # R29
    seed = first_seed_with_fire(day=3, business_id=SHOP_2)
    world = build(SMALL_MAP, seed=seed, day=3)
    businesses.fire(world)
    assert world.businesses[SHOP_2].fire_until == 3 + 5 - 1
    assert ("fire_started", SHOP_2) in [(e["type"], e["building"]) for e in world.events.entries]
    world.events.entries.clear()
    world.day = 8
    businesses.fire(world)
    assert [(e["type"], e["building"]) for e in world.events.entries][0] == (
        "fire_ended",
        SHOP_2,
    )


def test_factory_needs_two_present_workers_and_caps_stock() -> None:  # R7
    world = build(SMALL_MAP, [citizen(1, HOME_4), citizen(2, HOME_4)])
    employ(world, 1, FACTORY_3)
    citizens.go_to_work(world)
    businesses.produce(world)
    assert world.businesses[FACTORY_3].stock == 0
    employ(world, 2, FACTORY_3)
    world.businesses[FACTORY_3].stock = 197
    citizens.go_to_work(world)
    businesses.produce(world)
    assert world.businesses[FACTORY_3].stock == 200
    assert world.businesses[FACTORY_3].produced == 3


def test_prices_follow_stock() -> None:  # R18
    world = build(["S#S#S#S"])
    shops = world.businesses
    shops[1].stock, shops[1].price = 0, 990
    shops[2].stock, shops[2].price = 101, 900
    shops[3].stock, shops[3].price = 101, 710
    shops[4].stock, shops[4].price = 50, 900
    businesses.set_prices(world)
    assert [shops[i].price for i in (1, 2, 3, 4)] == [1000, 855, 700, 900]


def test_wholesale_qty_is_the_smallest_limit() -> None:  # R8
    world = build(SMALL_MAP, [citizen(1, HOME_1)], shop=1600)
    employ(world, 1, SHOP_2)
    world.businesses[FACTORY_3].stock = 50
    citizens.go_to_work(world)
    businesses.restock_from_factories(world)
    assert entries_today(world) == [("b2", "b3", 1500, "wholesale")]  # 1600 // 500 = 3 units
    assert world.businesses[SHOP_2].stock == 3
    assert world.businesses[FACTORY_3].stock == 47
    assert world.businesses[FACTORY_3].sold == 3


def test_closed_shop_or_burning_factory_means_no_wholesale() -> None:  # R8, R29
    world = build(SMALL_MAP, [citizen(1, HOME_1)], shop=5000, day=2)
    world.businesses[FACTORY_3].stock = 50
    citizens.go_to_work(world)  # nobody works at the shop: not open
    businesses.restock_from_factories(world)
    employ(world, 1, SHOP_2)
    world.businesses[FACTORY_3].fire_until = 2
    citizens.go_to_work(world)
    businesses.restock_from_factories(world)
    assert entries_today(world) == []


def test_short_wages_example_from_r17() -> None:  # R10, R14, R17
    world = build(SMALL_MAP, [citizen(1, HOME_1), citizen(2, HOME_1)], shop=1137, day=2)
    employ(world, 1, SHOP_2, hired_day=2)
    employ(world, 2, SHOP_2, hired_day=1)  # hired first, so paid first
    citizens.go_to_work(world)
    businesses.pay_wages(world)
    assert entries_today(world) == [
        ("b2", "c2", 900, "wage"),
        ("b2", "treasury", 100, "income_tax"),
        ("b2", "c1", 124, "wage"),
        ("b2", "treasury", 13, "income_tax"),
    ]
    assert world.events.entries[-1]["type"] == "wages_short"
    assert world.events.entries[-1]["amount"] == 863


def test_absent_workers_are_not_paid() -> None:  # R10
    world = build(SMALL_MAP, [citizen(1, HOME_1)], factory=5000, day=2)
    employ(world, 1, FACTORY_3)
    world.businesses[FACTORY_3].fire_until = 2
    citizens.go_to_work(world)
    businesses.pay_wages(world)
    assert entries_today(world) == []
    assert event_types(world) == []


def test_cash_above_cap_goes_to_treasury() -> None:  # R20
    world = build(SMALL_MAP, shop=60001, factory=60000)
    businesses.cap_cash(world)
    assert entries_today(world) == [("b2", "treasury", 1, "profit_tax")]


def test_spoilage_rounds_up() -> None:  # R19
    world = build(SMALL_MAP)
    shop = world.businesses[SHOP_2]
    for stock, left in [(1, 0), (50, 49), (51, 49), (0, 0)]:
        shop.stock = stock
        businesses.spoil(world)
        assert shop.stock == left


def test_revenue_window_counts_food_and_wholesale_only() -> None:  # R30
    world = build(SMALL_MAP, shop=1000, factory=0, bank=77, day=3)
    world.ledger.transfer(3, "b2", "b3", 500, "wholesale")
    world.ledger.transfer(3, "bank", "b3", 77, "loan")  # money in, but not revenue
    businesses.shift_revenue(world)
    assert world.businesses[FACTORY_3].revenue == [0, 0, 0, 0, 0, 0, 500]
    assert world.businesses[SHOP_2].revenue == [0] * 7


def test_broke_days_count_and_reset() -> None:  # R35
    world = build(SMALL_MAP, shop=0, factory=1)
    businesses.check_bankruptcy(world)
    assert world.businesses[SHOP_2].broke_days == 1
    world.businesses[FACTORY_3].broke_days = 5
    businesses.check_bankruptcy(world)
    assert world.businesses[FACTORY_3].broke_days == 0


def test_bankruptcy_liquidates_in_order() -> None:  # R35, R36
    # Factory 3 is broke for the 14th day, with 10 units, a loan and one worker.
    world = build(SMALL_MAP, [citizen(1, HOME_4)], shop=1000, factory=0, day=20)
    factory = world.businesses[FACTORY_3]
    factory.broke_days = 13
    factory.stock = 10
    factory.loan = Loan(principal=4000, outstanding=3000, installment=1000, next_due=21, missed=0)
    employ(world, 1, FACTORY_3)
    businesses.check_bankruptcy(world)
    assert entries_today(world) == [
        ("b2", "b3", 1000, "liquidation_sale"),  # shop 2 can pay for 4 units
        ("b3", "bank", 1000, "loan_seizure"),
    ]
    assert event_types(world) == ["loan_default", "bankrupt"]
    assert world.events.entries[0]["amount"] == 2000  # written off
    assert (factory.status, factory.stock, factory.sold, factory.lost) == ("bankrupt", 0, 4, 6)
    assert factory.loan is None
    assert world.businesses[SHOP_2].stock == 4
    assert world.businesses[SHOP_2].bought == 4
    assert world.citizens[1].job is None
    assert world.tiles[2][0] == "."
    assert cash_of_business(world, FACTORY_3) == 0


def test_bankrupt_cash_left_goes_to_treasury() -> None:  # R36.3
    world = build(SMALL_MAP, shop=5000, factory=0, day=20)
    world.businesses[FACTORY_3].broke_days = 13
    world.businesses[FACTORY_3].stock = 2
    businesses.check_bankruptcy(world)
    assert entries_today(world) == [
        ("b2", "b3", 500, "liquidation_sale"),
        ("b3", "treasury", 500, "liquidation"),
    ]
    assert world.ledger.cash("treasury") == 500
