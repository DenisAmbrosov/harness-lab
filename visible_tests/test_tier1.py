"""Tier 1 rules (R1-R13) on small hand-built cities. Map and helpers: citykit.py."""

from pathlib import Path

import pytest
from citykit import (
    FACTORY_3,
    HOME_1,
    HOME_4,
    SHOP_2,
    SMALL,
    business,
    citizen,
    edit,
    employ,
    entries,
    events_of,
    make_city,
    person,
    road,
    set_stock,
    with_reason,
)

pytestmark = pytest.mark.tier(1)


@pytest.mark.rule("R1")
def test_load_numbers_buildings_and_pays_opening_balances(tmp_path: Path) -> None:
    city = make_city(
        tmp_path,
        SMALL,
        [citizen(2, HOME_4, cash=300), citizen(1, HOME_1, cash=500)],
        treasury=1000,
        bank=2000,
        shop=700,
        factory=0,
    )
    state = city.state()
    assert state["day"] == 0
    assert state["homes"] == [{"id": 1, "row": 0, "col": 0}, {"id": 4, "row": 2, "col": 2}]
    assert [(b["id"], b["type"], b["price"]) for b in state["businesses"]] == [
        (2, "shop", 900),
        (3, "factory", None),
    ]
    # Order: treasury, bank, businesses by id, citizens by id. The factory's 0 is skipped.
    assert entries(city, 0) == [
        ("outside", "treasury", 1000, "opening"),
        ("outside", "bank", 2000, "opening"),
        ("outside", "b2", 700, "opening"),
        ("outside", "c1", 500, "opening"),
        ("outside", "c2", 300, "opening"),
    ]
    assert state["outside"]["cash"] == -4500
    assert (state["next_building_id"], state["next_citizen_id"]) == (5, 3)


@pytest.mark.rule("R1")
def test_load_sets_start_values_and_happiness(tmp_path: Path) -> None:
    city = make_city(
        tmp_path,
        SMALL,
        [citizen(1, HOME_1, hunger=30), citizen(2, HOME_1)],
        factory=100,
        business_cash=[{"row": 2, "col": 0, "cash": 5000}],
        road_condition=[{"row": 1, "col": 1, "condition": 7}],
    )
    state = city.state()
    assert business(state, FACTORY_3)["cash"] == 5000
    assert road(state, 1, 1)["condition"] == 7
    shop = business(state, SHOP_2)
    assert shop["revenue"] == [0] * 7
    assert (shop["stock"], shop["loan"], shop["credit"], shop["fire_until"]) == (0, None, "good", 0)
    one = person(state, 1)
    assert (one["job"], one["hired_day"], one["commute"], one["unhappy_days"]) == (
        None,
        None,
        None,
        0,
    )
    assert one["happiness"] == 80 - 30 // 2
    assert person(state, 2)["happiness"] == 80


@pytest.mark.rule("R2")
def test_ledger_entries_are_flat_and_only_appended(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)], shop=5000)
    before = city.ledger()
    city.step()
    after = city.ledger()
    assert after[: len(before)] == before
    assert entries(city, 1)[:2] == [
        ("b2", "c1", 900, "wage"),
        ("b2", "treasury", 100, "income_tax"),
    ]
    for entry in after:
        assert set(entry) == {"day", "from", "to", "amount", "reason"}
        assert entry["amount"] >= 1


@pytest.mark.rule("R3")
def test_distances_follow_roads_not_straight_lines(tmp_path: Path) -> None:
    # Home (0,0) and shop (0,2) are two tiles apart, but the road goes around the park.
    tiles = ["HPS", "#.#", "###"]
    city = make_city(tmp_path, tiles, [citizen(1, 1)])
    city.step()
    assert person(city.state(), 1)["commute"] == 4


@pytest.mark.rule("R3")
def test_building_without_road_cannot_be_reached(tmp_path: Path) -> None:
    city = make_city(tmp_path, ["H#.S"], [citizen(1, 1)])
    city.step()
    assert person(city.state(), 1)["job"] is None


@pytest.mark.rule("R4")
def test_hunger_rises_by_20_and_stops_at_100(tmp_path: Path) -> None:
    city = make_city(tmp_path, ["H#"], [citizen(1, 1, hunger=10), citizen(2, 1, hunger=90)])
    city.step()
    state = city.state()
    assert [person(state, i)["hunger"] for i in (1, 2)] == [30, 100]


@pytest.mark.rule("R5")
def test_jobs_go_to_the_nearest_business_until_it_is_full(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(i, HOME_1) for i in (1, 2, 3)])
    city.step()
    state = city.state()
    assert [person(state, i)["job"] for i in (1, 2, 3)] == [SHOP_2, SHOP_2, FACTORY_3]
    assert person(state, 3)["hired_day"] == 1
    assert [(e["citizen"], e["building"]) for e in events_of(city, "hired")] == [
        (1, 2),
        (2, 2),
        (3, 3),
    ]


@pytest.mark.rule("R5")
def test_tie_goes_to_lowest_id_and_homeless_take_no_job(tmp_path: Path) -> None:
    # Shop 1 and factory 2 share the entrance (0,1). Home 3 is 1 tile away from both.
    tiles = ["S#F", ".#.", ".#H"]
    city = make_city(tmp_path, tiles, [citizen(1, 3), citizen(2, 3)])
    city = edit(city, tmp_path, lambda s: person(s, 2).update(home=None))
    city.step()
    state = city.state()
    assert person(state, 1)["job"] == 1
    assert person(state, 2)["job"] is None


@pytest.mark.rule("R6")
def test_present_worker_gets_the_path_length_as_commute(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)])
    city = edit(city, tmp_path, lambda s: employ(s, 1, FACTORY_3))
    city.step()
    assert person(city.state(), 1)["commute"] == 2


@pytest.mark.rule("R6")
def test_worker_without_a_path_is_not_present(tmp_path: Path) -> None:
    # The factory at (2,0) has no road next to it.
    city = make_city(tmp_path, ["H#S", "...", "F.."], [citizen(1, HOME_1)], factory=5000)
    city = edit(city, tmp_path, lambda s: employ(s, 1, 3))
    city.step()
    assert person(city.state(), 1)["commute"] is None
    assert person(city.state(), 1)["job"] == 3


@pytest.mark.rule("R7")
def test_factory_makes_3_per_present_worker_with_at_least_2(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1), citizen(2, HOME_1)])

    def staff(state: dict) -> None:
        employ(state, 1, FACTORY_3)
        employ(state, 2, FACTORY_3)

    city = edit(city, tmp_path, staff)
    city.step()
    factory = business(city.state(), FACTORY_3)
    assert (factory["stock"], factory["produced"]) == (6, 6)


@pytest.mark.rule("R7")
def test_factory_with_one_worker_makes_nothing_and_stock_stops_at_200(tmp_path: Path) -> None:
    # In the one-worker case citizen 2 takes the free shop job, not the factory.
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1), citizen(2, HOME_1)])

    def setup(state: dict) -> None:
        employ(state, 1, FACTORY_3)
        employ(state, 2, FACTORY_3)
        set_stock(state, FACTORY_3, 196)

    one_worker = edit(city, tmp_path, lambda s: employ(s, 1, FACTORY_3))
    one_worker.step()
    assert business(one_worker.state(), FACTORY_3)["produced"] == 0
    capped = edit(city, tmp_path, setup)
    capped.step()
    assert business(capped.state(), FACTORY_3)["stock"] == 200


@pytest.mark.rule("R8")
def test_open_shop_below_30_buys_from_the_nearest_factory(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)], shop=6000)

    def setup(state: dict) -> None:
        employ(state, 1, SHOP_2)
        set_stock(state, FACTORY_3, 50)

    city = edit(city, tmp_path, setup)
    city.step()
    # qty = min(80 - 0, 50, 6000 // 500) = 12
    assert with_reason(city, "wholesale") == [("b2", "b3", 6000)]
    state = city.state()
    assert (business(state, FACTORY_3)["stock"], business(state, FACTORY_3)["sold"]) == (38, 12)
    assert business(state, SHOP_2)["bought"] == 12


@pytest.mark.rule("R8")
def test_shop_with_30_or_more_does_not_order(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)], shop=6000)

    def setup(state: dict) -> None:
        employ(state, 1, SHOP_2)
        set_stock(state, FACTORY_3, 50)
        set_stock(state, SHOP_2, 30)

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "wholesale") == []


@pytest.mark.rule("R9")
def test_hungry_citizen_buys_one_meal_at_the_nearest_open_shop(tmp_path: Path) -> None:
    city = make_city(
        tmp_path, SMALL, [citizen(1, HOME_1, cash=2000, hunger=50), citizen(2, HOME_1)]
    )

    def setup(state: dict) -> None:
        employ(state, 2, SHOP_2)
        set_stock(state, SHOP_2, 50)

    city = edit(city, tmp_path, setup)
    city.step()
    # Price stays 900 (stock 50). Tax 45.
    assert with_reason(city, "food") == [("c1", "b2", 855)]
    state = city.state()
    assert person(state, 1)["hunger"] == 70 - 30
    assert business(state, SHOP_2)["sold"] == 1


@pytest.mark.rule("R9")
def test_citizen_who_cannot_pay_the_price_buys_nothing(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1, cash=899, hunger=50), citizen(2, HOME_1)])

    def setup(state: dict) -> None:
        employ(state, 2, SHOP_2)
        set_stock(state, SHOP_2, 50)

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "food") == []
    assert person(city.state(), 1)["hunger"] == 70


@pytest.mark.rule("R10")
def test_present_worker_is_paid_the_wage(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)], factory=5000)
    city = edit(city, tmp_path, lambda s: employ(s, 1, FACTORY_3))
    city.step()
    assert with_reason(city, "wage") == [("b3", "c1", 900)]


@pytest.mark.rule("R10")
def test_absent_worker_is_paid_nothing(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)], factory=5000)

    def setup(state: dict) -> None:
        employ(state, 1, FACTORY_3)
        road(state, 1, 1)["condition"] = 0  # cuts home 1 off from the factory

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "wage") == []


@pytest.mark.rule("R11")
def test_rent_is_paid_on_day_7(tmp_path: Path) -> None:
    city = make_city(tmp_path, ["H#"], [citizen(1, 1, cash=2000)])

    def setup(state: dict) -> None:
        state["day"] = 6
        person(state, 1)["missed_rent"] = 1

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "rent") == [("c1", "treasury", 1400)]
    assert person(city.state(), 1)["missed_rent"] == 0


@pytest.mark.rule("R11")
def test_no_rent_on_other_days(tmp_path: Path) -> None:
    city = make_city(tmp_path, ["H#"], [citizen(1, 1, cash=2000)])
    city = edit(city, tmp_path, lambda s: s.update(day=5))
    city.step()
    assert with_reason(city, "rent") == []


@pytest.mark.rule("R12")
def test_event_has_all_seven_keys(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)])
    city.step()
    assert city.events()[0] == {
        "day": 1,
        "type": "hired",
        "citizen": 1,
        "building": 2,
        "row": None,
        "col": None,
        "amount": None,
    }


@pytest.mark.rule("R12")
def test_events_are_logged_in_the_order_they_happen(tmp_path: Path) -> None:
    # The commute to the factory wears (0,1) from 1 to 0: hired (step 3), then road_closed (17).
    city = make_city(
        tmp_path,
        SMALL,
        [citizen(1, HOME_1)],
        factory=1000,
        road_condition=[{"row": 0, "col": 1, "condition": 1}],
    )
    city = edit(city, tmp_path, lambda s: business(s, SHOP_2).update(fire_until=1))
    city.step()
    kinds = [(e["type"], e["citizen"], e["building"], e["row"], e["col"]) for e in city.events()]
    assert kinds[:2] == [("hired", 1, 3, None, None), ("road_closed", None, None, 0, 1)]


@pytest.mark.rule("R13")
def test_state_has_exactly_the_documented_keys(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)])
    state = city.state()
    assert set(state) == {
        "day",
        "seed",
        "rows",
        "cols",
        "tiles",
        "roads",
        "homes",
        "businesses",
        "citizens",
        "treasury",
        "bank",
        "outside",
        "next_building_id",
        "next_citizen_id",
    }
    assert state["tiles"] == SMALL
    assert [(r["row"], r["col"]) for r in state["roads"]] == [(0, 1), (1, 1), (2, 1)]


@pytest.mark.rule("R13")
def test_state_returns_a_new_dict(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)])
    state = city.state()
    state["citizens"][0]["hunger"] = 99
    state["day"] = 50
    assert city.state()["day"] == 0
    assert person(city.state(), 1)["hunger"] == 0
