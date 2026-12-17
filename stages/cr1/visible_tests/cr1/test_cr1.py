"""CR1 (spec/changes/CR1.md): rent on a lease day, part payments, rent debt, eviction by debt.

Small hand-built cities through citykit.py. Every expected number is worked out from the CR text
in a comment next to it. Constants: RENT 1400, PARK_RENT_EXTRA 200, RENT_RESERVE 1000,
LATE_FEE_PCT 5, EVICT_DEBT 4500, RENT_PERIOD 7. The treasury starts at 0 in every test, so no
benefit (R21) is paid before the first rent reaches the treasury.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from city import City
from citykit import (
    citizen,
    edit,
    employ,
    entries,
    events_of,
    make_city,
    person,
    seed_without_fire,
    with_reason,
)

pytestmark = pytest.mark.tier(4)

SPEC = Path(__file__).resolve().parents[2] / "spec"
TINY = SPEC / "examples" / "tiny"

N = ["H#"]  # home 1 alone on a road, no park
# Home 1 at (0,1) is 1 from the park at (0,0): rent 1600. Home 2 at (0,4) is 4 away: rent 1400.
PARK = ["PH#.H", "..###"]
H_F = ["H#F"]  # home 1 and factory 2, same entrance (0,1): commute 0
W = ["H" + "." * 22 + "S", "#" * 24]  # home 1 and shop 2, commute 23


def setup(city: City, tmp_path: Path, changes: dict[int, dict[str, Any]]) -> City:
    """Change citizen fields (never cash) and load the city back."""

    def change(state: dict) -> None:
        for cid, fields in changes.items():
            person(state, cid).update(fields)

    return edit(city, tmp_path, change)


def amounts(city: City, kind: str) -> list[tuple[int, int | None, int | None]]:
    return [(e["citizen"], e["building"], e["amount"]) for e in events_of(city, kind)]


@pytest.mark.rule("R1")
def test_citizens_start_with_rent_due_7_and_no_debt(tmp_path: Path) -> None:
    city = make_city(tmp_path, N, [citizen(1, 1, cash=500), citizen(2, 1, hunger=30)])
    keys = {"id", "status", "home", "job", "hired_day", "cash", "hunger", "happiness"}
    keys |= {"commute", "unhappy_days", "rent_due", "rent_debt"}
    for record in city.state()["citizens"]:
        assert set(record) == keys
        assert record["rent_due"] == 7  # R1.3: RENT_PERIOD
        assert record["rent_debt"] == 0


@pytest.mark.rule("R11")
def test_a_home_near_a_park_costs_1600(tmp_path: Path) -> None:
    city = make_city(tmp_path, PARK, [citizen(1, 1, 5000, 40), citizen(2, 2, 5000, 40)])
    city.step(7)
    # Home 1: 1400 + 200. Home 2 has no park within 3 tiles: 1400. Both have cash for it.
    assert entries(city, 7) == [("c1", "treasury", 1600, "rent"), ("c2", "treasury", 1400, "rent")]
    assert [c["rent_due"] for c in city.state()["citizens"]] == [14, 14]


@pytest.mark.rule("R11")
def test_worked_example_day_7(tmp_path: Path) -> None:
    city = make_city(tmp_path, PARK, [citizen(1, 1, 2100, 40)])
    city.step(7)
    # owed 1600, paid min(1600, 2100 - 1000) = 1100, debt 500, fee 25, debt 525.
    assert entries(city, 7) == [("c1", "treasury", 1100, "rent")]
    assert amounts(city, "rent_missed") == [(1, 1, 525)]
    c1 = person(city.state(), 1)
    assert (c1["cash"], c1["rent_debt"], c1["rent_due"]) == (1000, 525, 14)


@pytest.mark.rule("R11")
def test_the_tenant_keeps_the_reserve(tmp_path: Path) -> None:
    people = [citizen(1, 1, 2400, 40), citizen(2, 1, 2399, 40), citizen(3, 1, 900, 40)]
    city = make_city(tmp_path, N, people)
    city.step(7)
    # c1: paid min(1400, 1400) = 1400, no debt. c2: paid 1399, debt 1, fee 1 * 5 // 100 = 0.
    # c3: cash below the reserve, paid 0, debt 1400, fee 70, debt 1470.
    assert with_reason(city, "rent") == [("c1", "treasury", 1400), ("c2", "treasury", 1399)]
    state = city.state()
    assert [(c["cash"], c["rent_debt"]) for c in state["citizens"]] == [
        (1000, 0),
        (1000, 1),
        (900, 1470),
    ]
    assert amounts(city, "rent_missed") == [(2, 1, 1), (3, 1, 1470)]


@pytest.mark.rule("R11")
def test_old_debt_is_paid_first(tmp_path: Path) -> None:
    city = make_city(tmp_path, PARK, [citizen(1, 1, 3000, 40), citizen(2, 2, 5000, 40)])
    city = setup(
        city, tmp_path, {1: {"rent_debt": 525, "rent_due": 1}, 2: {"rent_debt": 300, "rent_due": 1}}
    )
    city.step()
    # c1 (the worked example's day 14): owed 1600 + 525 = 2125, paid min(2125, 2000) = 2000,
    # arrears 525, rent 1475, debt 125, fee 6, debt 131.
    # c2: owed 1400 + 300 = 1700, paid 1700, arrears 300, rent 1400, no debt, nothing missed.
    assert entries(city, 1) == [
        ("c1", "treasury", 525, "rent_arrears"),
        ("c1", "treasury", 1475, "rent"),
        ("c2", "treasury", 300, "rent_arrears"),
        ("c2", "treasury", 1400, "rent"),
    ]
    assert amounts(city, "rent_missed") == [(1, 1, 131)]
    state = city.state()
    assert [(c["rent_debt"], c["rent_due"]) for c in state["citizens"]] == [(131, 8), (0, 8)]


@pytest.mark.rule("R11")
def test_every_tenant_has_their_own_rent_day(tmp_path: Path) -> None:
    city = make_city(tmp_path, N, [citizen(1, 1, 5000, 40), citizen(2, 1, 5000, 40)])
    city = setup(city, tmp_path, {2: {"rent_due": 10}})
    city.step(9)
    # Day 7: only c1 is due. c2 is not handled on day 7.
    assert with_reason(city, "rent") == [("c1", "treasury", 1400)]
    city.step()
    assert [(e["day"], e["from"]) for e in city.ledger() if e["reason"] == "rent"] == [
        (7, "c1"),
        (10, "c2"),
    ]
    assert [c["rent_due"] for c in city.state()["citizens"]] == [14, 17]


@pytest.mark.rule("R22")
def test_late_fee_is_floored_and_only_owed(tmp_path: Path) -> None:
    city = make_city(tmp_path, N, [citizen(1, 1, 2301, 40), citizen(2, 1, 2381, 40)])
    city = setup(city, tmp_path, {1: {"rent_due": 1}, 2: {"rent_due": 1}})
    city.step()
    # c1: paid 1301, debt 99, fee 99 * 5 // 100 = 4, debt 103.
    # c2: paid 1381, debt 19, fee 19 * 5 // 100 = 0, debt 19. No money moves for a fee.
    assert entries(city, 1) == [("c1", "treasury", 1301, "rent"), ("c2", "treasury", 1381, "rent")]
    assert city.state()["treasury"]["cash"] == 2682
    assert events_of(city, "rent_missed") == [
        {"day": 1, "type": "rent_missed", "citizen": 1, "building": 1, "row": None, "col": None,
         "amount": 103},
        {"day": 1, "type": "rent_missed", "citizen": 2, "building": 1, "row": None, "col": None,
         "amount": 19},
    ]  # fmt: skip
    assert [c["rent_debt"] for c in city.state()["citizens"]] == [103, 19]


@pytest.mark.rule("R22")
def test_a_debt_above_4500_evicts(tmp_path: Path) -> None:
    seed = seed_without_fire(1, [2])
    city = make_city(tmp_path, H_F, [citizen(1, 1, 0, 40), citizen(2, 1, 0, 40)], seed=seed)

    def change(state: dict) -> None:
        person(state, 1).update(rent_debt=2886, rent_due=1)
        person(state, 2).update(rent_debt=2887, rent_due=1)
        employ(state, 2, 2)

    city = edit(city, tmp_path, change)
    city.step()
    # c1: owed 1400 + 2886 = 4286, fee 4286 * 5 // 100 = 214, debt 4500: not above, stays.
    # c2: owed 4287, fee 214, debt 4501: evicted. No cash, so nothing is collected (R43).
    assert amounts(city, "rent_missed") == [(1, 1, 4500), (2, 1, 4501)]
    assert amounts(city, "evicted") == [(2, 1, 4501)]
    c1, c2 = city.state()["citizens"]
    assert (c1["home"], c1["rent_debt"], c1["rent_due"]) == (1, 4500, 8)
    assert (c2["home"], c2["job"], c2["hired_day"], c2["rent_due"]) == (None, None, None, None)
    assert (c2["rent_debt"], c2["commute"]) == (4501, 0)  # the debt follows; commute stays


@pytest.mark.rule("R43")
def test_debt_is_collected_from_the_homeless_without_reserve(tmp_path: Path) -> None:
    city = make_city(tmp_path, N, [citizen(1, 1, 1000, 40), citizen(2, 1, 2000, 40)])
    city = setup(
        city,
        tmp_path,
        {
            1: {"rent_debt": 3087, "rent_due": 1},
            2: {"home": None, "rent_due": None, "rent_debt": 500},
        },
    )
    city.step()
    # c1: owed 4487, paid 0 (cash = reserve), fee 224, debt 4711 > 4500: evicted. Then the
    # second pass takes all 1000 cents: debt 3711. c2 (homeless at load): pays all 500.
    assert amounts(city, "evicted") == [(1, 1, 4711)]
    assert entries(city, 1) == [
        ("c1", "treasury", 1000, "rent_arrears"),
        ("c2", "treasury", 500, "rent_arrears"),
    ]
    city.step()  # c1 has no cash left, c2 no debt: nothing more is collected
    assert entries(city, 2) == []
    assert [(c["cash"], c["rent_debt"]) for c in city.state()["citizens"]] == [(0, 3711), (1500, 0)]


@pytest.mark.rule("R37")
def test_a_departing_tenant_settles_the_debt_first(tmp_path: Path) -> None:
    seed = seed_without_fire(1, [2])
    city = make_city(tmp_path, W, [citizen(1, 1, 2500, 100), citizen(2, 1, 1500, 100)], seed=seed)

    def change(state: dict) -> None:
        for cid in (1, 2):
            person(state, cid).update(rent_debt=2000, unhappy_days=6)
            employ(state, cid, 2)

    city = edit(city, tmp_path, change)
    city.step()
    # Happiness 80 - 100 // 2 - min(23, 20) = 10: the 7th unhappy day, both leave.
    # c1: pays 2000 of debt, takes 500 out. c2: pays 1500, 500 written off, takes 0 out.
    assert with_reason(city, "rent_arrears") == [("c1", "treasury", 2000), ("c2", "treasury", 1500)]
    assert with_reason(city, "departure") == [("c1", "outside", 500)]
    kinds = ("debt_written_off", "departed")
    assert [
        (e["type"], e["citizen"], e["amount"]) for e in city.events() if e["type"] in kinds
    ] == [
        ("departed", 1, 500),
        ("debt_written_off", 2, 500),
        ("departed", 2, 0),
    ]
    assert [(c["status"], c["rent_debt"], c["rent_due"]) for c in city.state()["citizens"]] == [
        ("departed", 0, None),
        ("departed", 0, None),
    ]


@pytest.mark.rule("R37")
def test_a_homeless_departure_writes_off_what_collection_left(tmp_path: Path) -> None:
    city = make_city(tmp_path, N, [citizen(1, 1, 0, 100), citizen(2, 1, 300, 100)])
    homeless = {"home": None, "rent_due": None, "rent_debt": 800, "unhappy_days": 6}
    city = setup(city, tmp_path, {1: homeless, 2: homeless})
    city.step()
    # Step 14 (R43) comes before step 21: c2 pays 300 there, debt 500. Happiness 0, both leave.
    # c1: 800 written off. c2: 500 written off. Neither has cash left: departed amount 0.
    assert with_reason(city, "rent_arrears") == [("c2", "treasury", 300)]
    assert with_reason(city, "departure") == []
    assert amounts(city, "debt_written_off") == [(1, None, 800), (2, None, 500)]
    assert amounts(city, "departed") == [(1, None, 0), (2, None, 0)]
    assert [c["rent_debt"] for c in city.state()["citizens"]] == [0, 0]


@pytest.mark.rule("R38")
def test_an_arrival_has_its_own_rent_day(tmp_path: Path) -> None:
    city = make_city(tmp_path, N, [citizen(1, 1, 5000, 0)])
    city.step()
    # Day 1: c1 has hunger 20, happiness 70 >= 68, so c2 arrives in home 1: rent due on day 8.
    c2 = person(city.state(), 2)
    assert (c2["home"], c2["rent_due"], c2["rent_debt"]) == (1, 8, 0)
    city.step(7)
    # Arrival cash is at least 10000, so c2 pays in full on day 8, a day after c1.
    assert [(e["day"], e["from"], e["amount"]) for e in city.ledger() if e["reason"] == "rent"] == [
        (7, "c1", 1400),
        (8, "c2", 1400),
    ]


@pytest.mark.rule("I10")
def test_rent_books_hold_every_day(tmp_path: Path) -> None:
    city = make_city(tmp_path, N, [citizen(1, 1, 1000, 40), citizen(2, 1, 0, 40)])
    city = setup(city, tmp_path, {2: {"rent_debt": 3500}})
    for _ in range(14):
        city.step()
        state = city.state()
        for c in state["citizens"]:
            assert c["rent_debt"] >= 0
            if c["status"] == "departed":
                assert (c["rent_due"], c["rent_debt"]) == (None, 0)
            elif c["home"] is None:
                assert c["rent_due"] is None
            else:
                assert c["rent_due"] > state["day"]
    # c2: day 7 owed 4900, fee 245, debt 5145: evicted; homeless and starving it leaves on
    # day 13 (7 unhappy days) and 5145 is written off.
    assert amounts(city, "evicted") == [(2, 1, 5145)]
    assert amounts(city, "debt_written_off") == [(2, None, 5145)]


@pytest.mark.rule("R41")
def test_save_file_holds_the_rent_books(tmp_path: Path) -> None:
    city = make_city(tmp_path, PARK, [citizen(1, 1, 2100, 40)])
    city.step(9)
    path = tmp_path / "save.json"
    city.save(path)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == city.state_hash()
    loaded = City.load(path)
    assert loaded.state() == city.state()
    assert loaded.ledger() == city.ledger()
    assert loaded.events() == city.events()
    c1 = person(loaded.state(), 1)
    assert (c1["rent_due"], c1["rent_debt"]) == (14, 525)  # the worked example after day 7


@pytest.mark.rule("R42")
def test_resume_across_a_rent_day_with_debt(tmp_path: Path) -> None:
    straight = make_city(tmp_path, PARK, [citizen(1, 1, 2100, 40)])
    resumed = make_city(tmp_path, PARK, [citizen(1, 1, 2100, 40)])
    straight.step(9)
    resumed.step(9)
    resumed.save(tmp_path / "day9.json")
    resumed = City.load(tmp_path / "day9.json")
    for _ in range(6):
        straight.step()
        resumed.step()
        assert resumed.state_hash() == straight.state_hash()
    # Day 7 puts 1100 in the treasury, day 8 pays c1 a benefit of 800: cash 1800. Day 14:
    # owed 2125, paid 800 (arrears 525, rent 275), debt 1325, fee 66, debt 1391.
    assert entries(resumed, 14) == [
        ("c1", "treasury", 525, "rent_arrears"),
        ("c1", "treasury", 275, "rent"),
    ]
    c1 = person(resumed.state(), 1)
    assert (c1["rent_debt"], c1["rent_due"]) == (1391, 21)


@pytest.mark.rule("EX")
def test_tiny_example_matches_cr1_expected(tmp_path: Path) -> None:
    want = json.loads((SPEC / "changes" / "CR1-expected.json").read_text(encoding="utf-8"))
    city = City.from_files(TINY / "map.json", TINY / "citizens.json", want["seed"])
    for day in range(want["days"] + 1):
        if day > 0:
            city.step()
        assert city.state_hash() == want["hashes"][str(day)], f"hash differs on day {day}"
    assert city.ledger() == want["ledger"]
    assert city.events() == want["events"]
    assert city.state() == want["state"]
