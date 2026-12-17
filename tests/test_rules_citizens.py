"""R4, R5, R6, R9, R11, R15, R22, R24, R37, R38 on small hand-built cities (see city_builders)."""

from city import citizens
from city.chance import draw
from city.citymap import set_road_condition
from city.constants import ARRIVAL_HAPPINESS, RENT
from city_builders import (
    FACTORY_3,
    HOME_1,
    HOME_4,
    SHOP_2,
    SMALL_MAP,
    build,
    cash_of_business,
    cash_of_citizen,
    citizen,
    employ,
    entries_today,
    event_types,
)


def test_hunger_rises_and_stops_at_max() -> None:  # R4
    world = build(SMALL_MAP, [citizen(1, HOME_1, hunger=10), citizen(2, HOME_1, hunger=90)])
    citizens.raise_hunger(world)
    assert world.citizens[1].hunger == 30
    assert world.citizens[2].hunger == 100


def test_jobs_fill_nearest_business_then_next() -> None:  # R5, R23
    world = build(SMALL_MAP, [citizen(i, HOME_1) for i in (1, 2, 3)], day=4)
    citizens.take_jobs(world)
    assert [world.citizens[i].job for i in (1, 2, 3)] == [SHOP_2, SHOP_2, FACTORY_3]
    assert world.citizens[3].hired_day == 4
    assert event_types(world) == ["hired"] * 3


def test_burning_business_hires_nobody() -> None:  # R5, R29
    world = build(SMALL_MAP, [citizen(1, HOME_1)], day=3)
    world.businesses[SHOP_2].fire_until = 3
    citizens.take_jobs(world)
    assert world.citizens[1].job == FACTORY_3


def test_homeless_never_take_a_job() -> None:  # R5
    world = build(SMALL_MAP, [citizen(1, HOME_1)])
    world.citizens[1].home = None
    citizens.take_jobs(world)
    assert world.citizens[1].job is None


def test_present_worker_commutes_and_makes_a_trip() -> None:  # R6
    world = build(SMALL_MAP, [citizen(1, HOME_1)])
    employ(world, 1, FACTORY_3)
    citizens.go_to_work(world)
    assert world.citizens[1].commute == 2
    assert world.trips == {(0, 1): 1, (1, 1): 1, (2, 1): 1}


def test_no_path_or_fire_means_not_present() -> None:  # R6, R27, R29
    world = build(SMALL_MAP, [citizen(1, HOME_1), citizen(2, HOME_4)], day=5)
    employ(world, 1, FACTORY_3)
    employ(world, 2, FACTORY_3)
    world.businesses[FACTORY_3].fire_until = 5
    citizens.go_to_work(world)
    assert world.citizens[2].commute is None
    world.businesses[FACTORY_3].fire_until = 0
    set_road_condition(world, (1, 1), 0)
    citizens.go_to_work(world)
    assert world.citizens[1].commute is None  # cut off
    assert world.citizens[1].job == FACTORY_3  # keeps the job
    assert world.citizens[2].commute == 0


def test_meal_splits_price_into_food_and_sales_tax() -> None:  # R9, R15
    world = build(SMALL_MAP, [citizen(1, HOME_1, cash=2000, hunger=70), citizen(2, HOME_4)])
    employ(world, 2, SHOP_2)
    world.businesses[SHOP_2].stock = 5
    world.businesses[SHOP_2].price = 945
    citizens.go_to_work(world)
    citizens.buy_meals(world)
    assert entries_today(world) == [
        ("c1", "b2", 898, "food"),
        ("c1", "treasury", 47, "sales_tax"),
    ]
    assert world.citizens[1].hunger == 40
    assert world.businesses[SHOP_2].stock == 4
    assert world.businesses[SHOP_2].sold == 1


def test_no_meal_when_cash_below_price_or_not_hungry() -> None:  # R9
    world = build(
        SMALL_MAP,
        [citizen(1, HOME_1, cash=944, hunger=70), citizen(2, HOME_4), citizen(3, HOME_1, 5000, 40)],
    )
    employ(world, 2, SHOP_2)
    world.businesses[SHOP_2].stock = 5
    world.businesses[SHOP_2].price = 945
    citizens.go_to_work(world)
    citizens.buy_meals(world)
    assert entries_today(world) == []


def test_closed_shop_sells_nothing() -> None:  # R9, G8: no present worker, not open
    world = build(SMALL_MAP, [citizen(1, HOME_1, cash=5000, hunger=70)])
    world.businesses[SHOP_2].stock = 5
    citizens.go_to_work(world)
    citizens.buy_meals(world)
    assert entries_today(world) == []


def test_rent_paid_in_full_resets_missed() -> None:  # R11
    world = build(SMALL_MAP, [citizen(1, HOME_1, cash=RENT)], day=7)
    world.citizens[1].missed_rent = 1
    citizens.collect_rent(world)
    assert entries_today(world) == [("c1", "treasury", RENT, "rent")]
    assert world.citizens[1].missed_rent == 0


def test_rent_only_on_rent_days() -> None:  # R11
    world = build(SMALL_MAP, [citizen(1, HOME_1, cash=RENT)], day=8)
    citizens.collect_rent(world)
    assert entries_today(world) == []


def test_second_miss_in_a_row_evicts() -> None:  # R22
    world = build(SMALL_MAP, [citizen(1, HOME_1, cash=RENT - 1)], day=7)
    employ(world, 1, SHOP_2)
    citizens.collect_rent(world)
    assert world.citizens[1].missed_rent == 1
    world.day = 14
    citizens.collect_rent(world)
    assert event_types(world) == ["rent_missed", "rent_missed", "evicted"]
    evicted = world.citizens[1]
    assert (evicted.home, evicted.job, evicted.hired_day, evicted.missed_rent) == (
        None,
        None,
        None,
        0,
    )
    assert world.events.entries[-1]["building"] == HOME_1
    assert cash_of_citizen(world, 1) == RENT - 1  # nothing paid


def test_happiness_formula() -> None:  # R24
    world = build(["H#.....", "...H..P"], [citizen(1, 1, hunger=31), citizen(2, 2, hunger=0)])
    one, two = world.citizens[1], world.citizens[2]
    assert citizens.happiness_formula(world, one) == 80 - 15
    one.commute = 25  # capped at COMMUTE_CAP
    assert citizens.happiness_formula(world, one) == 80 - 15 - 20
    assert citizens.happiness_formula(world, two) == 80 + 10  # park at distance 3
    one.home = None
    one.hunger = 100
    assert citizens.happiness_formula(world, one) == 0  # clamped


def test_unhappy_days_count_up_and_reset() -> None:  # R24
    world = build(SMALL_MAP, [citizen(1, HOME_1, hunger=100)])
    world.citizens[1].home = None  # homeless: 80 - 50 - 50 < 20
    citizens.update_happiness(world)
    citizens.update_happiness(world)
    assert world.citizens[1].unhappy_days == 2
    world.citizens[1].home = HOME_1
    world.citizens[1].hunger = 0
    citizens.update_happiness(world)
    assert world.citizens[1].unhappy_days == 0


def test_departure_takes_all_cash_outside() -> None:  # R37
    world = build(SMALL_MAP, [citizen(1, HOME_1, cash=321), citizen(2, HOME_1)])
    employ(world, 1, SHOP_2)
    world.citizens[1].unhappy_days = 7
    world.citizens[2].unhappy_days = 6
    citizens.depart_unhappy(world)
    assert entries_today(world) == [("c1", "outside", 321, "departure")]
    gone = world.citizens[1]
    assert (gone.status, gone.home, gone.job) == ("departed", None, None)
    assert world.citizens[2].status == "active"
    assert world.events.entries[-1]["amount"] == 321


def test_arrival_goes_to_lowest_home_with_room() -> None:  # R38
    world = build(SMALL_MAP, [citizen(i, HOME_1) for i in (1, 2, 3, 4)], seed=9, day=2)
    for c in world.citizens.values():
        c.happiness = ARRIVAL_HAPPINESS
    citizens.admit_arrival(world)
    newcomer = world.citizens[5]
    assert newcomer.home == HOME_4  # home 1 is full
    assert world.next_citizen_id == 6
    brought = 10000 + draw(9, 2, "arrival", 5) % 10001
    assert entries_today(world) == [("outside", "c5", brought, "arrival")]
    assert newcomer.happiness == 80


def test_no_arrival_below_average_happiness_or_with_nobody() -> None:  # R38
    world = build(SMALL_MAP, [citizen(1, HOME_1), citizen(2, HOME_1)])
    world.citizens[1].happiness = ARRIVAL_HAPPINESS
    world.citizens[2].happiness = ARRIVAL_HAPPINESS - 1  # average one below
    citizens.admit_arrival(world)
    assert len(world.citizens) == 2
    empty = build(SMALL_MAP, [])
    citizens.admit_arrival(empty)
    assert empty.citizens == {}


def test_shop_cash_unaffected_by_failed_purchase() -> None:  # R9.2
    world = build(SMALL_MAP, [citizen(1, HOME_1, cash=10, hunger=90), citizen(2, HOME_4)], shop=7)
    employ(world, 2, SHOP_2)
    world.businesses[SHOP_2].stock = 3
    citizens.go_to_work(world)
    citizens.buy_meals(world)
    assert cash_of_business(world, SHOP_2) == 7
    assert world.citizens[1].hunger == 90
