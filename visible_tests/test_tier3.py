"""Tier 3 rules (R30-R42) on small hand-built cities. Map and helpers: citykit.py."""

import hashlib
from pathlib import Path

import pytest
from city import City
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
    set_loan,
    set_stock,
    with_reason,
)

pytestmark = pytest.mark.tier(3)

TINY = Path(__file__).resolve().parent.parent / "spec" / "examples" / "tiny"


def staffed_factory(tmp_path: Path, **cash: int) -> City:
    """SMALL with citizens 1 and 2 working in the factory."""
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1), citizen(2, HOME_1)], **cash)

    def staff(state: dict) -> None:
        employ(state, 1, FACTORY_3)
        employ(state, 2, FACTORY_3)

    return edit(city, tmp_path, staff)


@pytest.mark.rule("R30")
def test_revenue_window_drops_oldest_and_appends_today(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL)
    city = edit(city, tmp_path, lambda s: business(s, SHOP_2).update(revenue=[1, 2, 3, 4, 5, 6, 7]))
    city.step()
    assert business(city.state(), SHOP_2)["revenue"] == [2, 3, 4, 5, 6, 7, 0]


@pytest.mark.rule("R30")
def test_revenue_counts_food_paid_to_the_shop(tmp_path: Path) -> None:
    city = make_city(
        tmp_path, SMALL, [citizen(1, HOME_1, cash=2000, hunger=50), citizen(2, HOME_1)]
    )

    def setup(state: dict) -> None:
        employ(state, 2, SHOP_2)
        set_stock(state, SHOP_2, 50)

    city = edit(city, tmp_path, setup)
    city.step()
    assert business(city.state(), SHOP_2)["revenue"] == [0, 0, 0, 0, 0, 0, 855]


@pytest.mark.rule("R31")
def test_loan_is_three_times_recent_revenue(tmp_path: Path) -> None:
    city = staffed_factory(tmp_path, factory=500, bank=100000)
    city = edit(city, tmp_path, lambda s: business(s, FACTORY_3).update(revenue=[0] * 6 + [1000]))
    city.step()
    assert with_reason(city, "loan") == [("bank", "b3", 3000)]
    assert business(city.state(), FACTORY_3)["loan"] == {
        "principal": 3000,
        "outstanding": 3000,
        "installment": 750,
        "next_due": 8,
        "missed": 0,
    }
    assert [(e["building"], e["amount"]) for e in events_of(city, "loan_issued")] == [(3, 3000)]


@pytest.mark.rule("R31")
def test_no_loan_below_1000_or_after_default(tmp_path: Path) -> None:
    poor_bank = staffed_factory(tmp_path, factory=500, bank=999)
    poor_bank = edit(poor_bank, tmp_path, lambda s: business(s, 3).update(revenue=[1000] * 7))
    poor_bank.step()
    assert with_reason(poor_bank, "loan") == []
    defaulted = staffed_factory(tmp_path, factory=500, bank=100000)

    def setup(state: dict) -> None:
        business(state, FACTORY_3).update(revenue=[1000] * 7, credit="defaulted")

    defaulted = edit(defaulted, tmp_path, setup)
    defaulted.step()
    assert with_reason(defaulted, "loan") == []


@pytest.mark.rule("R32")
def test_payment_on_the_due_day_principal_then_interest(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, factory=5000, bank=10000)
    city = edit(city, tmp_path, lambda s: set_loan(s, FACTORY_3, 4000, 4000, next_due=1))
    city.step()
    paid = [e for e in city.ledger() if e["day"] == 1 and e["to"] == "bank"]
    assert [(e["amount"], e["reason"]) for e in paid] == [
        (1000, "loan_principal"),
        (40, "loan_interest"),
    ]
    loan = business(city.state(), FACTORY_3)["loan"]
    assert (loan["outstanding"], loan["next_due"]) == (3000, 8)


@pytest.mark.rule("R32")
def test_last_payment_removes_the_loan(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, factory=5000, bank=10000)
    city = edit(city, tmp_path, lambda s: set_loan(s, FACTORY_3, 4000, 500, next_due=1))
    city.step()
    assert with_reason(city, "loan_principal") == [("b3", "bank", 500)]
    assert with_reason(city, "loan_interest") == [("b3", "bank", 5)]
    assert business(city.state(), FACTORY_3)["loan"] is None
    assert [e["building"] for e in events_of(city, "loan_repaid")] == [FACTORY_3]


@pytest.mark.rule("R33")
def test_missed_payment_moves_next_due(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, factory=100, bank=10000)
    city = edit(city, tmp_path, lambda s: set_loan(s, FACTORY_3, 4000, 4000, next_due=1))
    city.step()
    assert with_reason(city, "loan_principal") == []
    missed = events_of(city, "loan_payment_missed")
    assert [(e["building"], e["amount"]) for e in missed] == [(3, 1040)]
    loan = business(city.state(), FACTORY_3)["loan"]
    assert (loan["missed"], loan["next_due"]) == (1, 8)


@pytest.mark.rule("R33")
def test_second_miss_seizes_cash_and_writes_off_the_rest(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, factory=100, bank=10000)

    def setup(state: dict) -> None:
        set_loan(state, FACTORY_3, 4000, 4000, next_due=1)
        business(state, FACTORY_3)["loan"]["missed"] = 1

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "loan_seizure") == [("b3", "bank", 100)]
    assert [e["amount"] for e in events_of(city, "loan_default")] == [3900]
    factory = business(city.state(), FACTORY_3)
    assert (factory["loan"], factory["credit"], factory["status"]) == (None, "defaulted", "active")


@pytest.mark.rule("R34")
def test_receivable_is_the_sum_of_outstanding(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)], bank=100000, shop=100, factory=5000)

    def setup(state: dict) -> None:
        employ(state, 1, SHOP_2)
        business(state, SHOP_2)["revenue"] = [0] * 6 + [2000]
        set_loan(state, FACTORY_3, 4000, 4000, next_due=1)

    city = edit(city, tmp_path, setup)
    city.step()
    state = city.state()
    # Factory pays 1000 of its 4000. The shop borrows 3 * 2000.
    assert state["bank"]["receivable"] == 3000 + 6000
    assert state["bank"]["cash"] == 100000 + 1000 + 40 - 6000


@pytest.mark.rule("R35")
def test_fourteenth_day_at_zero_cash_is_bankruptcy(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, shop=10)

    def setup(state: dict) -> None:
        business(state, SHOP_2)["broke_days"] = 13
        business(state, FACTORY_3)["broke_days"] = 13

    city = edit(city, tmp_path, setup)
    city.step()
    state = city.state()
    assert (business(state, SHOP_2)["status"], business(state, SHOP_2)["broke_days"]) == (
        "active",
        0,
    )
    assert business(state, FACTORY_3)["status"] == "bankrupt"
    assert [e["building"] for e in events_of(city, "bankrupt")] == [FACTORY_3]


@pytest.mark.rule("R36")
def test_liquidation_sells_stock_then_hands_cash_to_the_treasury(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)], shop=3000)

    def setup(state: dict) -> None:
        employ(state, 1, FACTORY_3)
        set_stock(state, FACTORY_3, 20)
        business(state, FACTORY_3)["broke_days"] = 13

    city = edit(city, tmp_path, setup)
    city.step()
    # qty = min(20, 3000 // 250) = 12
    assert with_reason(city, "liquidation_sale") == [("b2", "b3", 3000)]
    assert with_reason(city, "liquidation") == [("b3", "treasury", 3000)]
    state = city.state()
    factory = business(state, FACTORY_3)
    assert (factory["cash"], factory["stock"], factory["sold"], factory["lost"]) == (0, 0, 12, 8)
    assert business(state, SHOP_2)["stock"] == 12
    assert person(state, 1)["job"] is None
    assert state["tiles"][2] == ".#H"


@pytest.mark.rule("R36")
def test_liquidation_closes_the_loan_before_the_treasury_gets_the_rest(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, shop=3000, bank=10000)

    def setup(state: dict) -> None:
        set_stock(state, FACTORY_3, 20)
        business(state, FACTORY_3)["broke_days"] = 13
        set_loan(state, FACTORY_3, 2000, 2000, next_due=8)

    city = edit(city, tmp_path, setup)
    city.step()
    assert with_reason(city, "loan_seizure") == [("b3", "bank", 2000)]
    assert with_reason(city, "liquidation") == [("b3", "treasury", 1000)]
    assert [e["type"] for e in city.events() if e["building"] == FACTORY_3] == [
        "loan_default",
        "bankrupt",
    ]


@pytest.mark.rule("R37")
def test_seventh_unhappy_day_in_a_row_departs(tmp_path: Path) -> None:
    city = make_city(tmp_path, ["H#"], [citizen(1, 1, cash=500, hunger=80)])
    city = edit(city, tmp_path, lambda s: person(s, 1).update(home=None, unhappy_days=6))
    city.step()
    assert with_reason(city, "departure") == [("c1", "outside", 500)]
    assert [(e["citizen"], e["amount"]) for e in events_of(city, "departed")] == [(1, 500)]
    one = person(city.state(), 1)
    assert (one["status"], one["cash"], one["home"]) == ("departed", 0, None)


@pytest.mark.rule("R37")
def test_a_happy_day_resets_the_count(tmp_path: Path) -> None:
    city = make_city(tmp_path, ["H#"], [citizen(1, 1, cash=500)])
    city = edit(city, tmp_path, lambda s: person(s, 1).update(unhappy_days=6))
    city.step()
    one = person(city.state(), 1)
    assert (one["status"], one["unhappy_days"]) == ("active", 0)


@pytest.mark.rule("R38")
def test_arrival_when_average_happiness_is_68_or_more(tmp_path: Path) -> None:
    city = make_city(tmp_path, ["H#"], [citizen(1, 1)])
    city.step()  # hunger 20, happiness 80 - 10 = 70
    cash = 10000 + draw(0, 1, "arrival", 2) % 10001
    assert with_reason(city, "arrival") == [("outside", "c2", cash)]
    newcomer = person(city.state(), 2)
    assert (newcomer["home"], newcomer["hunger"], newcomer["happiness"]) == (1, 0, 80)
    assert city.state()["next_citizen_id"] == 3


@pytest.mark.rule("R38")
def test_no_arrival_below_68(tmp_path: Path) -> None:
    city = make_city(tmp_path, ["H#"], [citizen(1, 1, hunger=10)])
    city.step()  # hunger 30, happiness 80 - 15 = 65
    assert with_reason(city, "arrival") == []


@pytest.mark.rule("R39")
def test_home_is_built_when_almost_full(tmp_path: Path) -> None:
    city = make_city(tmp_path, ["H#.."], [citizen(i, 1) for i in (1, 2, 3, 4)], treasury=60000)
    city.step()
    assert with_reason(city, "build_home") == [("treasury", "outside", 50000)]
    state = city.state()
    assert state["tiles"] == ["H#H."]
    assert state["homes"] == [{"id": 1, "row": 0, "col": 0}, {"id": 2, "row": 0, "col": 2}]
    built = events_of(city, "home_built")
    assert [(e["building"], e["row"], e["col"], e["amount"]) for e in built] == [(2, 0, 2, 50000)]


@pytest.mark.rule("R39")
def test_no_home_while_5_percent_is_free(tmp_path: Path) -> None:
    city = make_city(tmp_path, ["H#.."], [citizen(i, 1) for i in (1, 2, 3)], treasury=60000)
    city.step()
    assert with_reason(city, "build_home") == []


@pytest.mark.rule("R40")
def test_benefits_come_before_the_repair(tmp_path: Path) -> None:
    def run(treasury: int) -> City:
        road = [{"row": 0, "col": 1, "condition": 100}]
        city = make_city(tmp_path, ["H#"], [citizen(1, 1)], treasury=treasury, road_condition=road)
        city.step()
        return city

    assert with_reason(run(5600), "road_repair") == []  # 5600 - 800 = 4800
    assert with_reason(run(5800), "road_repair") == [("treasury", "outside", 5000)]


@pytest.mark.rule("R41")
def test_save_file_is_the_canonical_text_and_loads_back(tmp_path: Path) -> None:
    city = City.from_files(TINY / "map.json", TINY / "citizens.json", 42)
    city.step(5)
    path = tmp_path / "save.json"
    city.save(path)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == city.state_hash()
    loaded = City.load(path)
    assert loaded.state() == city.state()
    assert loaded.ledger() == city.ledger()
    assert loaded.events() == city.events()


@pytest.mark.rule("R42")
def test_resume_gives_the_same_hashes(tmp_path: Path) -> None:
    straight = City.from_files(TINY / "map.json", TINY / "citizens.json", 42)
    resumed = City.from_files(TINY / "map.json", TINY / "citizens.json", 42)
    straight.step(3)
    resumed.step(3)
    resumed.save(tmp_path / "day3.json")
    resumed = City.load(tmp_path / "day3.json")
    for _ in range(7):
        straight.step()
        resumed.step()
        assert resumed.state_hash() == straight.state_hash()
