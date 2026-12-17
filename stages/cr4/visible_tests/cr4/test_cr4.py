"""CR4 (spec/changes/CR4.md): buses, walk limit, late workers, the bus cost.

Most maps are one long road on row 1 with buildings on row 0: a building at column k has its
entrance at (1, k), so the path from a home at column h to a business at column k has
length L = k - h (G6.6).
"""

import json
from pathlib import Path
from typing import Any

import pytest
from city import City
from citykit import (
    business,
    citizen,
    edit,
    employ,
    entries,
    events_of,
    make_city,
    person,
    road,
    seed_without_fire,
    set_stock,
    with_reason,
)

pytestmark = pytest.mark.tier(4)

SPEC = Path(__file__).resolve().parents[2] / "spec"


def line(length: int, end: str = "F") -> list[str]:
    """Home 1 at (0,0), business 2 at (0,length): L = length."""
    return ["H" + "." * (length - 1) + end, "#" * (length + 1)]


def one_worker(tmp_path: Path, length: int, cash: int, days: int = 1, **money: Any) -> City:
    """Citizen 1 in home 1, working at business 2 (hired day 0) at distance `length`."""
    money.setdefault("factory", 5000)
    seed = seed_without_fire(days, [2])
    city = make_city(tmp_path, line(length), [citizen(1, 1, cash)], seed=seed, **money)
    return edit(city, tmp_path, lambda s: employ(s, 1, 2))


@pytest.mark.rule("R6")
def test_long_way_is_a_bus_ride_paid_in_step_4(tmp_path: Path) -> None:
    # Worked example: L = 14, cash 2000. Fare 150 first entry of the day,
    # commute = 2 + (14 + 2) // 3 = 7.
    city = one_worker(tmp_path, 14, 2000, treasury=5000)
    city.step()
    c1 = person(city.state(), 1)
    assert (c1["travel"], c1["commute"]) == ("bus", 7)
    assert entries(city, 1)[0] == ("c1", "treasury", 150, "bus_fare")


@pytest.mark.rule("R6")
def test_boundaries_l5_rides_l4_walks_and_149_cents_walk(tmp_path: Path) -> None:
    # Homes 1 (0,0) and 2 (0,1), factory 3 (0,5): L = 5 from home 1, L = 4 from home 2.
    # c1: L 5, cash 150 -> bus, commute 2 + 7 // 3 = 4. c2: L 4 -> walk 4 although rich.
    # c3: L 5, cash 149 -> walk 5.
    people = [citizen(1, 1, 150), citizen(2, 2, 5000), citizen(3, 1, 149)]
    city = make_city(tmp_path, ["HH...F", "######"], people, factory=5000)

    def jobs(state: dict) -> None:
        for cid in (1, 2, 3):
            employ(state, cid, 3)

    city = edit(city, tmp_path, jobs)
    city.step()
    got = [
        (person(city.state(), i)["travel"], person(city.state(), i)["commute"]) for i in (1, 2, 3)
    ]
    assert got == [("bus", 4), ("walk", 4), ("walk", 5)]
    assert with_reason(city, "bus_fare") == [("c1", "treasury", 150)]


@pytest.mark.rule("R6")
def test_no_bus_today_l14_stays_home_and_l12_walks(tmp_path: Path) -> None:
    # Homes at columns 0 and 2, factory 3 at column 14: L = 14 and L = 12. bus_off_day is
    # day 1, so nobody rides: c1 (L 14 > WALK_LIMIT) is not present, c2 walks 12.
    tiles = ["H.H" + "." * 11 + "F", "#" * 15]
    city = make_city(tmp_path, tiles, [citizen(1, 1, 2000), citizen(2, 2, 2000)], factory=5000)

    def setup(state: dict) -> None:
        employ(state, 1, 3)
        employ(state, 2, 3)
        state["bus_off_day"] = 1

    city = edit(city, tmp_path, setup)
    city.step()
    c1, c2 = person(city.state(), 1), person(city.state(), 2)
    assert (c1["travel"], c1["commute"], c1["job"]) == (None, None, 3)
    assert (c2["travel"], c2["commute"]) == ("walk", 12)
    assert with_reason(city, "bus_fare") == []
    assert [to for _, to, _ in with_reason(city, "wage")] == ["c2"]


@pytest.mark.rule("R6")
def test_too_far_without_fare_makes_no_trip_and_a_rider_wears_the_road_once(
    tmp_path: Path,
) -> None:
    # L = 13. c1 has 0 cents: no bus, 13 > 12, not present, no trip. c2 rides: one trip, so
    # each of the 14 road tiles of the path loses exactly 1.
    people = [citizen(1, 1, 0), citizen(2, 1, 500)]
    city = make_city(tmp_path, line(13), people, factory=5000)

    def jobs(state: dict) -> None:
        employ(state, 1, 2)
        employ(state, 2, 2)

    city = edit(city, tmp_path, jobs)
    city.step()
    state = city.state()
    assert (person(state, 1)["commute"], person(state, 1)["travel"]) == (None, None)
    assert person(state, 2)["travel"] == "bus"
    assert {road(state, 1, col)["condition"] for col in range(14)} == {999}


@pytest.mark.rule("R6")
def test_fare_is_paid_before_meals(tmp_path: Path) -> None:
    # c1 works at shop 2, L = 6, has 1000 and hunger 30 -> 50 on day 1. The fare leaves 850,
    # below the price 900 (stock 50 keeps the price), so no meal and hunger stays 50.
    city = make_city(tmp_path, line(6, "S"), [citizen(1, 1, 1000, 30)], shop=5000)

    def setup(state: dict) -> None:
        employ(state, 1, 2)
        set_stock(state, 2, 50)

    city = edit(city, tmp_path, setup)
    city.step()
    assert person(city.state(), 1)["travel"] == "bus"
    assert person(city.state(), 1)["hunger"] == 50
    assert with_reason(city, "food") == []


@pytest.mark.rule("R47")
def test_late_walker_gets_the_cut_wage_and_tax_on_it(tmp_path: Path) -> None:
    # Worked example: L = 10, cash 100: walk, commute 10 > 8, late.
    # wage = 1000 - 1000 * 20 // 100 = 800, T(800) = 80.
    city = one_worker(tmp_path, 10, 100)
    city.step()
    assert person(city.state(), 1)["travel"] == "walk"
    assert entries(city, 1) == [("b2", "c1", 720, "wage"), ("b2", "treasury", 80, "income_tax")]


@pytest.mark.rule("R47")
def test_commute_8_is_on_time_and_9_is_late(tmp_path: Path) -> None:
    # Homes at columns 0 and 1, factory 3 at column 9: c1 walks 9 (late), c2 walks 8.
    # c1: 800 gross -> 720 + 80. c2: 1000 gross -> 900 + 100. Paid by (hired_day, id).
    tiles = ["HH.......F", "#" * 10]
    city = make_city(tmp_path, tiles, [citizen(1, 1), citizen(2, 2)], factory=5000)

    def jobs(state: dict) -> None:
        employ(state, 1, 3)
        employ(state, 2, 3)

    city = edit(city, tmp_path, jobs)
    city.step()
    assert [person(city.state(), i)["commute"] for i in (1, 2)] == [9, 8]
    assert with_reason(city, "wage") == [("b3", "c1", 720), ("b3", "c2", 900)]


@pytest.mark.rule("R47")
def test_late_bus_rider_loses_20_percent_of_a_raised_wage(tmp_path: Path) -> None:
    # L = 30 by bus: commute = 2 + 32 // 3 = 12, late. Day 8, hired day 0: full wage
    # 1000 + 50 * (8 // 7) = 1050, cut 1050 - 1050 * 20 // 100 = 840. Week gross 0, so
    # tax T(840) = 84 and the worker gets 756.
    seed = seed_without_fire(8, [2])
    city = make_city(tmp_path, line(30), [citizen(1, 1, 2000)], seed=seed, factory=5000)

    def setup(state: dict) -> None:
        employ(state, 1, 2)
        state["day"] = 7
        person(state, 1)["rent_due"] = 14

    city = edit(city, tmp_path, setup)
    city.step()
    assert person(city.state(), 1)["commute"] == 12
    assert [e for e in entries(city, 8) if e[3] in ("wage", "income_tax")] == [
        ("b2", "c1", 756, "wage"),
        ("b2", "treasury", 84, "income_tax"),
    ]


@pytest.mark.rule("R47")
def test_wages_short_counts_against_the_cut_wage(tmp_path: Path) -> None:
    # Late worker (L = 10) owed 800; the factory has 500: g = 500 (450 + 50 tax),
    # wages_short amount 800 - 500 = 300.
    city = one_worker(tmp_path, 10, 0, factory=500)
    city.step()
    assert with_reason(city, "wage") == [("b2", "c1", 450)]
    assert [e["amount"] for e in events_of(city, "wages_short")] == [300]


@pytest.mark.rule("R47")
def test_borrowing_compares_cash_with_full_wages_not_cut_ones(tmp_path: Path) -> None:
    # Factory 2 (even id, bank 2) has 900 cents and one late worker (cut wage 800, full 1000).
    # R31.3 uses the full wage: 900 < 1000, so it borrows 3 * 1000 = 3000 from bank 2
    # (which opens with 100000 * 25 // 100 = 25000). The cut wage 800 is then paid: 720 + 80.
    city = make_city(tmp_path, line(10), [citizen(1, 1)], factory=900, bank=100000)

    def setup(state: dict) -> None:
        employ(state, 1, 2)
        business(state, 2)["revenue"] = [0, 0, 0, 0, 0, 0, 1000]

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "loan") == [("bank2", "b2", 3000)]
    assert with_reason(city, "wage") == [("b2", "c1", 720)]


@pytest.mark.rule("R48")
def test_a_day_with_a_ride_costs_the_treasury_1200_after_wages(tmp_path: Path) -> None:
    # L = 6, treasury 5000: fare 150, wage 900 + 100 tax, then bus_cost 1200 in step 13b.
    # Treasury 5000 + 150 + 100 - 1200 = 4050.
    city = one_worker(tmp_path, 6, 2000, treasury=5000)
    city.step()
    assert entries(city, 1) == [
        ("c1", "treasury", 150, "bus_fare"),
        ("b2", "c1", 900, "wage"),
        ("b2", "treasury", 100, "income_tax"),
        ("treasury", "outside", 1200, "bus_cost"),
    ]
    assert city.state()["treasury"]["cash"] == 4050


@pytest.mark.rule("R48")
def test_fares_of_the_day_can_pay_the_bus_cost(tmp_path: Path) -> None:
    # Treasury opens with 1000. Fare 150 + income tax 100 make 1250 >= 1200: paid, 50 left.
    city = one_worker(tmp_path, 6, 2000, treasury=1000)
    city.step()
    assert with_reason(city, "bus_cost") == [("treasury", "outside", 1200)]
    assert city.state()["treasury"]["cash"] == 50
    assert events_of(city, "bus_suspended") == []


@pytest.mark.rule("R48")
def test_unpaid_bus_cost_stops_the_buses_for_one_day(tmp_path: Path) -> None:
    # Treasury opens with 0. Day 1: ride, treasury 250 < 1200: no cost, bus_off_day 2, event.
    # Day 2: no bus, L = 6 is walked, no fare, no step 13b. Day 3: the bus runs again
    # (commute 2 + 8 // 3 = 4), treasury 600 < 1200: suspended again, bus_off_day 4.
    city = one_worker(tmp_path, 6, 5000, days=3)
    city.step()
    assert city.state()["bus_off_day"] == 2
    assert [(e["day"], e["citizen"], e["amount"]) for e in events_of(city, "bus_suspended")] == [
        (1, None, None)
    ]
    city.step()
    c1 = person(city.state(), 1)
    assert (c1["travel"], c1["commute"]) == ("walk", 6)
    city.step()
    c1 = person(city.state(), 1)
    assert (c1["travel"], c1["commute"]) == ("bus", 4)
    assert city.state()["bus_off_day"] == 4
    assert [e["day"] for e in city.ledger() if e["reason"] == "bus_fare"] == [1, 3]
    assert [e["day"] for e in events_of(city, "bus_suspended")] == [1, 3]
    assert with_reason(city, "bus_cost") == []


@pytest.mark.rule("R40")
def test_bus_cost_comes_after_benefits_and_tax_refunds(tmp_path: Path) -> None:
    # Day 7 (end of a tax week). c1 rides (L = 6), hired day 1 so wage 1000, week so far
    # 1000 gross / 100 tax: tax T(2000) - T(1000) = 100, week 2000 < 3000 -> refund 200.
    # c2 lives in home 3, which has no road: jobless, gets the 800 benefit.
    # Treasury 1800 + 150 + 100 = 2050, benefit -> 1250, refund -> 1050 < 1200: no bus cost.
    tiles = ["H.....F", "#######", ".......", "H......"]
    city = make_city(
        tmp_path,
        tiles,
        [citizen(1, 1, 2000), citizen(2, 3)],
        seed=seed_without_fire(7, [2]),
        treasury=1800,
        factory=5000,
    )

    def setup(state: dict) -> None:
        employ(state, 1, 2, hired_day=1)
        state["day"] = 6
        person(state, 1).update(week_gross=1000, week_tax=100)

    city = edit(city, tmp_path, setup)
    city.step()
    spent = [e for e in entries(city, 7) if e[0] == "treasury"]
    assert spent == [("treasury", "c2", 800, "benefit"), ("treasury", "c1", 200, "tax_refund")]
    assert [e["day"] for e in events_of(city, "bus_suspended")] == [7]
    assert city.state()["bus_off_day"] == 8


@pytest.mark.rule("R24")
def test_happiness_counts_the_bus_trip_time(tmp_path: Path) -> None:
    # L = 14 by bus: commute 7. Hunger 20 after day 1: h = 80 - 10 - 7 = 63.
    city = one_worker(tmp_path, 14, 2000, treasury=5000)
    city.step()
    assert person(city.state(), 1)["happiness"] == 63


@pytest.mark.rule("R22")
def test_evicted_rider_keeps_travel_and_commute(tmp_path: Path) -> None:
    # c1 rides (L = 6, commute 4), then on rent day 1 owes 1400 + 5000 and can pay 250:
    # debt 6150 + 5 % fee = 6457 > 4500, evicted. travel and commute stay as in R22.
    city = make_city(tmp_path, line(6), [citizen(1, 1, 500)], treasury=5000, factory=5000)

    def setup(state: dict) -> None:
        employ(state, 1, 2)
        person(state, 1).update(rent_due=1, rent_debt=5000)

    city = edit(city, tmp_path, setup)
    city.step()
    c1 = person(city.state(), 1)
    assert [e["amount"] for e in events_of(city, "evicted")] == [6457]
    assert (c1["home"], c1["job"], c1["travel"], c1["commute"]) == (None, None, "bus", 4)


def expected() -> Any:
    return json.loads((SPEC / "changes" / "CR4-expected.json").read_text(encoding="utf-8"))


@pytest.mark.rule("EX")
def test_cr4_expected_hashes_ledger_events_and_state() -> None:
    want = expected()
    tiny = SPEC / "examples" / "tiny"
    city = City.from_files(tiny / "map.json", tiny / "citizens.json", want["seed"])
    for day in range(want["days"] + 1):
        if day > 0:
            city.step()
        assert city.state_hash() == want["hashes"][str(day)], f"hash differs on day {day}"
    assert city.ledger() == want["ledger"]
    assert city.events() == want["events"]
    assert city.state() == want["state"]
