"""Tier 2 rules (R14-R29) on small hand-built cities. Map and helpers: citykit.py."""

from pathlib import Path

import pytest
from citykit import (
    FACTORY_3,
    HOME_1,
    SHOP_2,
    SMALL,
    business,
    citizen,
    draw,
    edit,
    employ,
    events_of,
    make_city,
    person,
    road,
    set_stock,
    with_reason,
)

pytestmark = pytest.mark.tier(2)

THREE_SHOPS = ["S#S", ".#.", "S#H"]  # shops 1, 2, 3 and home 4, all on the road column


@pytest.mark.rule("R14")
def test_income_tax_is_withheld_worker_first_then_treasury(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)], factory=5000)
    city = edit(city, tmp_path, lambda s: employ(s, 1, FACTORY_3))
    city.step()
    wages = [e for e in city.ledger() if e["reason"] in ("wage", "income_tax")]
    assert [(e["from"], e["to"], e["amount"], e["reason"]) for e in wages] == [
        ("b3", "c1", 900, "wage"),
        ("b3", "treasury", 100, "income_tax"),
    ]


@pytest.mark.rule("R15")
def test_sales_tax_is_inside_the_price(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1, cash=2000, hunger=40)])

    def setup(state: dict) -> None:
        employ(state, 1, SHOP_2)
        set_stock(state, SHOP_2, 10)  # below 20, so the price rises to 945 first

    city = edit(city, tmp_path, setup)
    city.step()
    meal = [e for e in city.ledger() if e["reason"] in ("food", "sales_tax")]
    assert [(e["from"], e["to"], e["amount"], e["reason"]) for e in meal] == [
        ("c1", "b2", 898, "food"),
        ("c1", "treasury", 47, "sales_tax"),
    ]


@pytest.mark.rule("R16")
def test_zero_tax_is_not_written(tmp_path: Path) -> None:
    # g = min(1000, 5) = 5, tax 5 * 10 // 100 = 0: only the wage entry is written.
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)], factory=5)
    city = edit(city, tmp_path, lambda s: employ(s, 1, FACTORY_3))
    city.step()
    assert [e["reason"] for e in city.ledger() if e["day"] == 1][:1] == ["wage"]
    assert with_reason(city, "income_tax") == []
    assert with_reason(city, "wage") == [("b3", "c1", 5)]


@pytest.mark.rule("R17")
def test_short_wages_paid_in_hiring_order(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1), citizen(2, HOME_1)], factory=1137)

    def setup(state: dict) -> None:
        state["day"] = 3
        employ(state, 1, FACTORY_3, hired_day=2)
        employ(state, 2, FACTORY_3, hired_day=1)

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "wage") == [("b3", "c2", 900), ("b3", "c1", 124)]
    assert with_reason(city, "income_tax") == [("b3", "treasury", 100), ("b3", "treasury", 13)]
    assert [(e["building"], e["amount"]) for e in events_of(city, "wages_short")] == [(3, 863)]


@pytest.mark.rule("R18")
def test_price_rises_falls_or_stays_with_stock(tmp_path: Path) -> None:
    city = make_city(tmp_path, THREE_SHOPS)

    def setup(state: dict) -> None:
        set_stock(state, 1, 10)
        set_stock(state, 2, 50)
        set_stock(state, 3, 150)

    city = edit(city, tmp_path, setup)
    city.step()
    assert [b["price"] for b in city.state()["businesses"]] == [945, 900, 855]


@pytest.mark.rule("R18")
def test_price_stays_between_700_and_1000(tmp_path: Path) -> None:
    city = make_city(tmp_path, THREE_SHOPS)

    def setup(state: dict) -> None:
        business(state, 1)["price"] = 990
        business(state, 2)["price"] = 720
        set_stock(state, 2, 150)

    city = edit(city, tmp_path, setup)
    city.step()
    assert [b["price"] for b in city.state()["businesses"][:2]] == [1000, 700]


@pytest.mark.rule("R19")
def test_spoilage_is_two_percent_rounded_up(tmp_path: Path) -> None:
    city = make_city(tmp_path, THREE_SHOPS)

    def setup(state: dict) -> None:
        set_stock(state, 1, 10)
        set_stock(state, 2, 50)
        set_stock(state, 3, 150)

    city = edit(city, tmp_path, setup)
    city.step()
    shops = city.state()["businesses"]
    assert [(b["stock"], b["lost"]) for b in shops] == [(9, 1), (49, 1), (147, 3)]


@pytest.mark.rule("R19")
def test_factory_stock_does_not_spoil(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL)
    city = edit(city, tmp_path, lambda s: set_stock(s, FACTORY_3, 50))
    city.step()
    factory = business(city.state(), FACTORY_3)
    assert (factory["stock"], factory["lost"]) == (50, 0)


@pytest.mark.rule("R20")
def test_cash_above_60000_goes_to_the_treasury(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, factory=70000, shop=60000)
    city.step()
    assert with_reason(city, "profit_tax") == [("b3", "treasury", 10000)]


@pytest.mark.rule("R21")
def test_benefit_paid_while_the_treasury_has_800(tmp_path: Path) -> None:
    city = make_city(tmp_path, ["H#"], [citizen(1, 1), citizen(2, 1)], treasury=1000)
    city.step()
    assert with_reason(city, "benefit") == [("treasury", "c1", 800)]


@pytest.mark.rule("R21")
def test_no_benefit_with_a_job(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)], treasury=5000)
    city = edit(city, tmp_path, lambda s: road(s, 1, 1).update(condition=0))
    city = edit(city, tmp_path, lambda s: employ(s, 1, FACTORY_3))
    city.step()
    assert with_reason(city, "benefit") == []


@pytest.mark.rule("R22")
def test_second_missed_rent_evicts(tmp_path: Path) -> None:
    city = make_city(tmp_path, ["H#"], [citizen(1, 1), citizen(2, 1)])

    def setup(state: dict) -> None:
        state["day"] = 6
        person(state, 1)["missed_rent"] = 1

    city = edit(city, tmp_path, setup)
    city.step()
    assert [(e["type"], e["citizen"], e["building"]) for e in city.events()[:3]] == [
        ("rent_missed", 1, 1),
        ("evicted", 1, 1),
        ("rent_missed", 2, 1),
    ]
    state = city.state()
    assert (person(state, 1)["home"], person(state, 1)["missed_rent"]) == (None, 0)
    assert (person(state, 2)["home"], person(state, 2)["missed_rent"]) == (1, 1)


@pytest.mark.rule("R23")
def test_factory_has_six_job_places(tmp_path: Path) -> None:
    tiles = ["H#F", "H#."]  # home 1, factory 2, home 3
    people = [citizen(i, 1) for i in (1, 2, 3, 4)] + [citizen(i, 3) for i in (5, 6, 7)]
    city = make_city(tmp_path, tiles, people)
    city.step()
    assert [c["job"] for c in city.state()["citizens"][:7]] == [2, 2, 2, 2, 2, 2, None]


@pytest.mark.rule("R24")
def test_happiness_with_park_and_commute(tmp_path: Path) -> None:
    tiles = ["H#.", "P#.", "##S"]  # shop (2,2) has entrance (2,1); home 1 has entrance (0,1)
    city = make_city(tmp_path, tiles, [citizen(1, 1, hunger=20)])
    city.step()
    # hunger 40, commute 2, park at distance 1: 80 - 20 - 2 + 10
    assert person(city.state(), 1)["happiness"] == 68


@pytest.mark.rule("R24")
def test_homeless_lose_50_and_count_unhappy_days(tmp_path: Path) -> None:
    city = make_city(tmp_path, ["H#"], [citizen(1, 1, hunger=30)])

    def setup(state: dict) -> None:
        person(state, 1).update(home=None, unhappy_days=3)

    city = edit(city, tmp_path, setup)
    city.step()
    one = person(city.state(), 1)
    assert (one["happiness"], one["unhappy_days"]) == (80 - 25 - 50, 4)


@pytest.mark.rule("R25")
def test_same_files_and_seed_give_the_same_hashes(tmp_path: Path) -> None:
    def run() -> list[str]:
        city = make_city(tmp_path, SMALL, [citizen(i, HOME_1, cash=3000) for i in (1, 2, 3)])
        hashes = []
        for _ in range(10):
            city.step()
            hashes.append(city.state_hash())
        return hashes

    assert run() == run()


@pytest.mark.rule("R26")
def test_trips_wear_roads_and_zero_closes_them(tmp_path: Path) -> None:
    city = make_city(
        tmp_path,
        SMALL,
        [citizen(1, HOME_1), citizen(2, HOME_1)],
        factory=5000,
        road_condition=[{"row": 0, "col": 1, "condition": 2}],
    )

    def setup(state: dict) -> None:
        employ(state, 1, FACTORY_3)
        employ(state, 2, FACTORY_3)

    city = edit(city, tmp_path, setup)
    city.step()
    state = city.state()
    assert [r["condition"] for r in state["roads"]] == [0, 998, 998]
    closed = events_of(city, "road_closed")
    assert [(e["row"], e["col"]) for e in closed] == [(0, 1)]


@pytest.mark.rule("R27")
def test_paths_go_around_a_closed_road(tmp_path: Path) -> None:
    tiles = ["H##", "#.#", "###", ".F."]  # home 1, factory 2 with entrance (2,1)
    city = make_city(tmp_path, tiles, [citizen(1, 1)], factory=5000)
    open_city = edit(city, tmp_path, lambda s: employ(s, 1, 2))
    open_city.step()
    assert person(open_city.state(), 1)["commute"] == 4  # (0,1) (0,2) (1,2) (2,2) (2,1)

    def close(state: dict) -> None:
        employ(state, 1, 2)
        road(state, 0, 1)["condition"] = 0

    closed = edit(city, tmp_path, close)
    closed.step()
    assert person(closed.state(), 1)["commute"] == 2  # entrance is now (1,0)


@pytest.mark.rule("R28")
def test_lowest_condition_road_is_repaired(tmp_path: Path) -> None:
    city = make_city(
        tmp_path,
        SMALL,
        treasury=6000,
        road_condition=[
            {"row": 0, "col": 1, "condition": 200},
            {"row": 2, "col": 1, "condition": 150},
        ],
    )
    city.step()
    assert with_reason(city, "road_repair") == [("treasury", "outside", 5000)]
    assert [r["condition"] for r in city.state()["roads"]] == [200, 1000, 1000]
    repaired = events_of(city, "road_repaired")
    assert [(e["row"], e["col"], e["amount"]) for e in repaired] == [(2, 1, 5000)]


@pytest.mark.rule("R28")
def test_no_repair_without_5000(tmp_path: Path) -> None:
    city = make_city(
        tmp_path, SMALL, treasury=4999, road_condition=[{"row": 0, "col": 1, "condition": 10}]
    )
    city.step()
    assert with_reason(city, "road_repair") == []


@pytest.mark.rule("R29")
def test_fire_starts_when_the_draw_is_divisible_by_120(tmp_path: Path) -> None:
    seed = next(s for s in range(10000) if draw(s, 1, "fire", SHOP_2) % 120 == 0)
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)], seed=seed)
    city.step()
    assert business(city.state(), SHOP_2)["fire_until"] == 5
    assert [e["building"] for e in events_of(city, "fire_started")] == [SHOP_2]
    assert person(city.state(), 1)["job"] == FACTORY_3  # a burning shop hires nobody


@pytest.mark.rule("R29")
def test_fire_ends_the_day_after_fire_until(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL)

    def setup(state: dict) -> None:
        state["day"] = 3
        business(state, SHOP_2)["fire_until"] = 3

    city = edit(city, tmp_path, setup)
    city.step()
    assert [(e["day"], e["building"]) for e in events_of(city, "fire_ended")] == [(4, SHOP_2)]
