"""CR3 (spec/changes/CR3.md): pay rises, income tax in bands, refunds at the end of the tax week.

Small hand-built cities, map and helpers in citykit.py. Every expected number is worked out from
the ticket in a comment. Citizens start with hunger 60 so that nobody arrives (R38) and the
shop, with no cash and no stock, sells no meals.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from city import City
from citykit import (
    FACTORY_3,
    HOME_1,
    HOME_4,
    SMALL,
    business,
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

# Home 1 (0,0) and factory 2 (0,2) share the entrance (0,1). Home 3 (2,0) has no road next to
# it, so its tenant can reach no job and stays jobless (benefits, R21).
CUT_OFF = ["H#F", "...", "H.."]


def week(state: dict, cid: int, gross: int, tax: int) -> None:
    person(state, cid).update(week_gross=gross, week_tax=tax)


def weeks(city: City, *ids: int) -> list[tuple[int, int]]:
    return [
        (person(city.state(), i)["week_gross"], person(city.state(), i)["week_tax"]) for i in ids
    ]


# --- R10 wages ---


@pytest.mark.rule("R10")
def test_first_raise_on_the_day_hired_day_plus_7(tmp_path: Path) -> None:
    # Day 7. c1 hired on day 0: (7 - 0) // 7 = 1 step, wage 1050, tax T(1050) = 105, net 945.
    # c2 hired on day 1: (7 - 1) // 7 = 0 steps, wage 1000, tax 100, net 900.
    people = [citizen(1, HOME_1, hunger=60), citizen(2, HOME_1, hunger=60)]
    city = make_city(tmp_path, SMALL, people, factory=5000)

    def setup(s: dict) -> None:
        s["day"] = 6
        employ(s, 1, FACTORY_3, 0)
        employ(s, 2, FACTORY_3, 1)

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "wage") == [("b3", "c1", 945), ("b3", "c2", 900)]
    assert with_reason(city, "income_tax") == [("b3", "treasury", 105), ("b3", "treasury", 100)]


@pytest.mark.rule("R10")
def test_raises_stop_after_6_steps(tmp_path: Path) -> None:
    # Day 60. c1 hired day 0: 60 // 7 = 8 steps, capped at 6: 1300, tax 130, net 1170.
    # c2 hired day 18: 42 // 7 = 6 steps: 1300 as well. c3 hired day 19: 41 // 7 = 5: 1250,
    # tax 125, net 1125.
    people = [citizen(i, HOME_1, hunger=60) for i in (1, 2, 3)]
    city = make_city(tmp_path, SMALL, people, factory=5000)

    def setup(s: dict) -> None:
        s["day"] = 59
        for cid, hired in ((1, 0), (2, 18), (3, 19)):
            employ(s, cid, FACTORY_3, hired)
            person(s, cid)["rent_due"] = 63

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "wage") == [("b3", "c1", 1170), ("b3", "c2", 1170), ("b3", "c3", 1125)]
    assert [x[2] for x in with_reason(city, "income_tax")] == [130, 130, 125]


@pytest.mark.rule("R10")
def test_a_new_job_starts_again_at_wage(tmp_path: Path) -> None:
    # c2 works at shop 2 since day 0. The shop has no cash and broke_days 13, so on day 16 it
    # goes bankrupt (R35) and c2 loses the job. On day 17 c2 takes the factory job (hired_day
    # 17): 0 steps, 1000, net 900. c1 at the factory since day 0: 17 // 7 = 2 steps, 1100, tax
    # 110, net 990. Hiring order: c1 (day 0), then c2 (day 17).
    people = [citizen(1, HOME_1, hunger=60), citizen(2, HOME_1, hunger=60)]
    seed = seed_without_fire(17, [2, 3])
    city = make_city(tmp_path, SMALL, people, seed=seed, factory=5000)

    def setup(s: dict) -> None:
        s["day"] = 15
        employ(s, 1, FACTORY_3, 0)
        employ(s, 2, 2, 0)
        business(s, 2)["broke_days"] = 13
        for cid in (1, 2):
            person(s, cid)["rent_due"] = 21

    city = edit(city, tmp_path, setup)
    city.step(2)
    assert person(city.state(), 2)["hired_day"] == 17
    day_17 = [e for e in entries(city, 17) if e[3] == "wage"]
    assert day_17 == [("b3", "c1", 990, "wage"), ("b3", "c2", 900, "wage")]


# --- R17 short wages ---


@pytest.mark.rule("R17")
def test_short_wages_count_the_raised_wage(tmp_path: Path) -> None:
    # Day 9, factory cash 1137. c1 hired day 0 and c2 hired day 2: one step each, 1050.
    # c1: g = 1050, tax 105, net 945. c2: g = min(1050, 87) = 87, tax T(87) = 8, net 79.
    # wages_short = (1050 - 1050) + (1050 - 87) = 963.
    people = [citizen(1, HOME_1, hunger=60), citizen(2, HOME_1, hunger=60)]
    city = make_city(tmp_path, SMALL, people, factory=1137)

    def setup(s: dict) -> None:
        s["day"] = 8
        employ(s, 1, FACTORY_3, 0)
        employ(s, 2, FACTORY_3, 2)
        for cid in (1, 2):
            person(s, cid)["rent_due"] = 14

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "wage") == [("b3", "c1", 945), ("b3", "c2", 79)]
    assert with_reason(city, "income_tax") == [("b3", "treasury", 105), ("b3", "treasury", 8)]
    assert [(e["building"], e["amount"]) for e in events_of(city, "wages_short")] == [(3, 963)]


# --- R31 borrowing ---


@pytest.mark.rule("R31")
def test_borrows_when_cash_is_below_the_raised_wage_bill(tmp_path: Path) -> None:
    # Day 16, two workers hired on days 0 and 1: 16 // 7 = 15 // 7 = 2 steps, 1100 each, so the
    # wage bill is 2200. Cash 2100 is below it (but not below the old 2000). Factory 3 is odd,
    # so bank 1, which opened with 50000 - 50000 * 25 // 100 = 37500.
    # want = 3 * 7000 = 21000, bank 1 holds it: loan 21000.
    people = [citizen(1, HOME_1, hunger=60), citizen(2, HOME_1, hunger=60)]
    city = make_city(tmp_path, SMALL, people, factory=2100, bank=50000)

    def setup(s: dict) -> None:
        s["day"] = 15
        employ(s, 1, FACTORY_3, 0)
        employ(s, 2, FACTORY_3, 1)
        business(s, FACTORY_3)["revenue"] = [1000] * 7
        for cid in (1, 2):
            person(s, cid)["rent_due"] = 21

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "loan") == [("bank1", "b3", 21000)]


# --- R14 income tax ---


@pytest.mark.rule("R14")
def test_worked_example_days_1_to_8(tmp_path: Path) -> None:
    # The ticket's worked example. The citizen of home 4 takes the factory job on day 1 (the
    # factory is 0 road tiles away). Days 1 to 5: 100 tax each. Day 6: T(6000) - T(5000) = 200.
    # Day 7: T(7000) - T(6000) = 200. Day 8, new week, 1050: T(1050) = 105.
    seed = seed_without_fire(8, [2, 3])
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_4, hunger=60)], seed=seed, factory=20000)
    city.step(8)
    assert [x[2] for x in with_reason(city, "wage")] == [900] * 5 + [800, 800, 945]
    assert [x[2] for x in with_reason(city, "income_tax")] == [100] * 5 + [200, 200, 105]
    assert weeks(city, 1) == [(1050, 105)]


@pytest.mark.rule("R14")
def test_one_payment_crossing_into_the_third_band(tmp_path: Path) -> None:
    # week_gross 6500, week_tax T(6500) = 500 + 300 = 800. g = 1000.
    # T(7500) = 500 + 400 + 500 * 35 // 100 = 1075. tax = 1075 - 800 = 275, net 725.
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1, hunger=60)], factory=5000)

    def setup(s: dict) -> None:
        employ(s, 1, FACTORY_3, 0)
        week(s, 1, 6500, 800)

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "wage") == [("b3", "c1", 725)]
    assert with_reason(city, "income_tax") == [("b3", "treasury", 275)]
    assert weeks(city, 1) == [(7500, 1075)]


@pytest.mark.rule("R14")
def test_tax_is_the_difference_of_two_floored_totals(tmp_path: Path) -> None:
    # week_gross 4995, week_tax T(4995) = 499. Factory cash 137, so g = 137.
    # T(5132) = 500 + 132 * 20 // 100 = 526. tax = 526 - 499 = 27, net 110.
    # (Taxing the two parts of the payment on their own would give 5 * 10 // 100 = 0 plus
    # 132 * 20 // 100 = 26: wrong.)
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1, hunger=60)], factory=137)

    def setup(s: dict) -> None:
        employ(s, 1, FACTORY_3, 0)
        week(s, 1, 4995, 499)

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "wage") == [("b3", "c1", 110)]
    assert with_reason(city, "income_tax") == [("b3", "treasury", 27)]
    assert weeks(city, 1) == [(5132, 526)]


@pytest.mark.rule("R14")
def test_whole_wage_goes_to_tax_and_the_zero_wage_is_skipped(tmp_path: Path) -> None:
    # week_gross 9 (T = 0). Factory cash 1, so g = 1. T(10) - T(9) = 1 - 0 = 1: the worker gets
    # 0 (no entry, R16), the treasury 1. week_gross 10, week_tax 1.
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1, hunger=60)], factory=1)

    def setup(s: dict) -> None:
        employ(s, 1, FACTORY_3, 0)
        week(s, 1, 9, 0)

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "wage") == []
    assert with_reason(city, "income_tax") == [("b3", "treasury", 1)]
    assert weeks(city, 1) == [(10, 1)]


@pytest.mark.rule("R14")
def test_the_week_follows_the_citizen_into_a_new_job(tmp_path: Path) -> None:
    # c1 earned 4500 this week in an earlier job (tax T(4500) = 450) and is jobless. On day 1
    # c1 takes the shop job (0 road tiles away). g = 1000: T(5500) - T(4500) = 600 - 450 = 150,
    # net 850.
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1, hunger=60)], shop=5000)
    city = edit(city, tmp_path, lambda s: week(s, 1, 4500, 450))
    city.step()
    assert with_reason(city, "wage") == [("b2", "c1", 850)]
    assert with_reason(city, "income_tax") == [("b2", "treasury", 150)]
    assert weeks(city, 1) == [(5500, 600)]


# --- R46 end of the tax week ---


@pytest.mark.rule("R46")
def test_refund_comes_before_rent_and_pays_it_in_full(tmp_path: Path) -> None:
    # Day 7. c1 (cash 1300, week 1000 / 100) is paid g = 1000 (hired day 1, no step): tax
    # T(2000) - T(1000) = 100, net 900, cash 2200. Step 13a: week_gross 2000 < 3000, the
    # treasury (5000 + 100) pays back week_tax = 200: cash 2400. Rent (CR1): owed 1400,
    # paid = min(1400, 2400 - 1000) = 1400, so no debt. Without the refund only 1200 is paid.
    city = make_city(
        tmp_path, SMALL, [citizen(1, HOME_1, cash=1300, hunger=60)], treasury=5000, factory=1000
    )

    def setup(s: dict) -> None:
        s["day"] = 6
        employ(s, 1, FACTORY_3, 1)
        week(s, 1, 1000, 100)

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "tax_refund") == [("treasury", "c1", 200)]
    assert with_reason(city, "rent") == [("c1", "treasury", 1400)]
    assert events_of(city, "rent_missed") == []
    assert weeks(city, 1) == [(0, 0)]


@pytest.mark.rule("R46")
def test_refund_below_3000_only_and_both_keys_reset(tmp_path: Path) -> None:
    # Day 7, both hired day 1, g = 1000 each, tax 100 each (T(3000) - T(2000) and
    # T(2999) - T(1999) are both 100). c1 ends the week at 3000 / 300: not below 3000, no
    # refund. c2 ends at 2999 / 299: refund 299. Both keys go to 0 for both.
    people = [citizen(1, HOME_1, hunger=60), citizen(2, HOME_1, hunger=60)]
    city = make_city(tmp_path, SMALL, people, treasury=5000, factory=2000)

    def setup(s: dict) -> None:
        s["day"] = 6
        employ(s, 1, FACTORY_3, 1)
        employ(s, 2, FACTORY_3, 1)
        week(s, 1, 2000, 200)
        week(s, 2, 1999, 199)

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "income_tax") == [("b3", "treasury", 100), ("b3", "treasury", 100)]
    assert with_reason(city, "tax_refund") == [("treasury", "c2", 299)]
    assert weeks(city, 1, 2) == [(0, 0), (0, 0)]


# --- R40 the treasury's order ---


@pytest.mark.rule("R40")
def test_benefits_first_then_refunds_by_id_while_the_treasury_lasts(tmp_path: Path) -> None:
    # Map CUT_OFF, day 7, treasury 900. c2 is paid g = 1000 at factory 2: tax T(2900) - T(1900)
    # = 100, treasury 1000. Step 13: c1 (home 3, no job within reach) gets the benefit 800,
    # treasury 200. Step 13a by id: c2 (2900 / 290) is owed 290 > 200: no refund. c3 is
    # homeless (1500 / 150): refund 150, treasury 50. All keys go to 0.
    people = [citizen(1, 3, hunger=60), citizen(2, 1, hunger=60), citizen(3, None, hunger=60)]
    city = make_city(tmp_path, CUT_OFF, people, treasury=900, factory=1000)

    def setup(s: dict) -> None:
        s["day"] = 6
        employ(s, 2, 2, 1)
        week(s, 2, 1900, 190)
        week(s, 3, 1500, 150)

    city = edit(city, tmp_path, setup)
    city.step()
    paid = [e for e in entries(city, 7) if e[3] in ("benefit", "tax_refund")]
    assert paid == [("treasury", "c1", 800, "benefit"), ("treasury", "c3", 150, "tax_refund")]
    assert city.state()["treasury"] == {"cash": 50}
    assert weeks(city, 1, 2, 3) == [(0, 0)] * 3


# --- Worked example of the ticket ---


def expected() -> Any:
    return json.loads((SPEC / "changes" / "CR3-expected.json").read_text(encoding="utf-8"))


@pytest.mark.rule("EX")
def test_tiny_hashes_for_days_0_to_10() -> None:
    want = expected()
    city = City.from_files(TINY / "map.json", TINY / "citizens.json", want["seed"])
    for day in range(want["days"] + 1):
        if day > 0:
            city.step()
        assert city.state_hash() == want["hashes"][str(day)], f"hash differs on day {day}"


@pytest.mark.rule("EX")
def test_tiny_ledger_events_and_state_after_day_10() -> None:
    want = expected()
    city = City.from_files(TINY / "map.json", TINY / "citizens.json", want["seed"])
    city.step(want["days"])
    assert city.ledger() == want["ledger"]
    assert city.events() == want["events"]
    assert city.state() == want["state"]
