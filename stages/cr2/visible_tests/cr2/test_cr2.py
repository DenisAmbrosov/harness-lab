"""CR2 (spec/changes/CR2.md): a second bank. Small hand-built cities; helpers in citykit.py.

Opening split used below: bank_cash 100000 gives bank 2 100000 * 25 // 100 = 25000 and
bank 1 the rest, 75000. Business ids: odd ids are with bank 1, even ids with bank 2.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from city import City
from citykit import (
    FACTORY_3,
    HOME_1,
    SHOP_2,
    SMALL,
    bank,
    business,
    citizen,
    edit,
    employ,
    entries,
    events_of,
    make_city,
    seed_without_fire,
    set_loan,
    set_stock,
    with_reason,
)

pytestmark = pytest.mark.tier(4)

SPEC = Path(__file__).resolve().parents[2] / "spec"

# X: home 1 (0,0), shop 2 (0,2), shop 3 (2,0), factory 4 (2,2). Shop 2 and factory 4 are
# both with bank 2, shop 3 with bank 1.
X = ["H#S", ".#.", "S#F"]
SHOP_X2, FACTORY_X4 = 2, 4


def banks_of(city: City) -> list[dict[str, Any]]:
    return city.state()["banks"]


def staffed_factory(tmp_path: Path, **cash: int) -> City:
    """SMALL with citizens 1 and 2 working in factory 3 (bank 1)."""
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1), citizen(2, HOME_1)], **cash)

    def staff(state: dict) -> None:
        employ(state, 1, FACTORY_3)
        employ(state, 2, FACTORY_3)

    return edit(city, tmp_path, staff)


def staffed_shop(tmp_path: Path, revenue: list[int], **cash: int) -> City:
    """SMALL with citizen 1 working in shop 2 (bank 2), which has the given revenue."""
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)], **cash)

    def staff(state: dict) -> None:
        employ(state, 1, SHOP_2)
        business(state, SHOP_2)["revenue"] = revenue

    return edit(city, tmp_path, staff)


def two_borrowers(tmp_path: Path, factory_revenue: list[int]) -> City:
    """Map X, bank_cash 100000. Shop 2 (bank 2) wants 3 * 10000 = 30000, factory 4 (bank 2)
    borrows after it. Both are short of their wages with cash 0."""
    seed = seed_without_fire(1, [2, 3, 4])
    city = make_city(tmp_path, X, [citizen(1, 1), citizen(2, 1)], bank=100000, seed=seed)

    def setup(state: dict) -> None:
        employ(state, 1, SHOP_X2)
        employ(state, 2, FACTORY_X4)
        business(state, SHOP_X2)["revenue"] = [0, 0, 0, 0, 0, 4000, 6000]
        business(state, FACTORY_X4)["revenue"] = factory_revenue

    return edit(city, tmp_path, setup)


@pytest.mark.rule("R1")
def test_opening_pays_both_banks_in_order_with_a_floored_share(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1, cash=4)], treasury=5, bank=100003, shop=7)
    # 100003 * 25 // 100 = 25000 for bank 2, the other 75003 for bank 1. The factory's 0 skipped.
    assert entries(city, 0) == [
        ("outside", "treasury", 5, "opening"),
        ("outside", "bank1", 75003, "opening"),
        ("outside", "bank2", 25000, "opening"),
        ("outside", "b2", 7, "opening"),
        ("outside", "c1", 4, "opening"),
    ]
    tiny = make_city(tmp_path, SMALL, bank=3)
    # 3 * 25 // 100 = 0: bank 2 gets nothing, so no entry for it.
    assert entries(tiny, 0) == [("outside", "bank1", 3, "opening")]


@pytest.mark.rule("R1")
def test_two_bank_records_and_a_home_bank_by_id_parity(tmp_path: Path) -> None:
    city = make_city(tmp_path, X, bank=1000)
    state = city.state()
    assert "bank" not in state
    # 1000 * 25 // 100 = 250 for bank 2, 750 for bank 1.
    assert state["banks"] == [
        {"id": 1, "cash": 750, "receivable": 0, "due_from_bank": 0},
        {"id": 2, "cash": 250, "receivable": 0, "due_from_bank": 0},
    ]
    assert [(b["id"], b["bank"]) for b in state["businesses"]] == [(2, 2), (3, 1), (4, 2)]


@pytest.mark.rule("R31")
def test_bank_1_lends_on_its_own_terms(tmp_path: Path) -> None:
    city = staffed_factory(tmp_path, factory=500, bank=100000)
    city = edit(city, tmp_path, lambda s: business(s, FACTORY_3).update(revenue=[0] * 6 + [1000]))
    city.step()
    # want = 3 * 1000 = 3000, bank 1 holds 75000: no help. installment = (3000 + 3) // 4.
    assert with_reason(city, "loan") == [("bank1", "b3", 3000)]
    assert with_reason(city, "interbank") == []
    assert business(city.state(), FACTORY_3)["loan"] == {
        "principal": 3000,
        "outstanding": 3000,
        "installment": 750,
        "next_due": 8,
        "missed": 0,
        "bank": 1,
    }


@pytest.mark.rule("R31")
def test_bank_2_lends_in_six_instalments(tmp_path: Path) -> None:
    city = staffed_shop(tmp_path, [0] * 6 + [1000], bank=100000)
    city.step()
    # want = 3000, bank 2 holds 25000. installment = (3000 + 5) // 6 = 500.
    assert with_reason(city, "loan") == [("bank2", "b2", 3000)]
    loan = business(city.state(), SHOP_2)["loan"]
    assert (loan["installment"], loan["bank"]) == (500, 2)
    assert bank(city.state(), 2)["receivable"] == 3000


@pytest.mark.rule("R31")
def test_short_lender_gets_help_from_the_other_bank(tmp_path: Path) -> None:
    city = staffed_shop(tmp_path, [0, 0, 0, 0, 0, 4000, 6000], bank=100000)
    city.step()
    # The worked example of CR2: want 30000, bank 2 is 5000 short, bank 1 helps with 5000.
    assert [e for e in entries(city, 1) if e[3] in ("interbank", "loan")] == [
        ("bank1", "bank2", 5000, "interbank"),
        ("bank2", "b2", 30000, "loan"),
    ]
    assert business(city.state(), SHOP_2)["loan"]["installment"] == 5000
    assert banks_of(city) == [
        {"id": 1, "cash": 70000, "receivable": 0, "due_from_bank": 5000},
        {"id": 2, "cash": 0, "receivable": 30000, "due_from_bank": 0},
    ]


@pytest.mark.rule("R31")
def test_help_is_limited_to_the_helpers_cash_above_the_floor(tmp_path: Path) -> None:
    city = staffed_factory(tmp_path, factory=500, bank=88000)
    city = edit(city, tmp_path, lambda s: business(s, FACTORY_3).update(revenue=[10000] * 7))
    city.step()
    # Bank 2 opens with 22000, bank 1 with 66000. want = 3 * 70000 = 210000.
    # help = min(210000 - 66000, max(0, 22000 - 20000)) = 2000, amount = 66000 + 2000.
    assert with_reason(city, "interbank") == [("bank2", "bank1", 2000)]
    assert with_reason(city, "loan") == [("bank1", "b3", 68000)]
    assert banks_of(city) == [
        {"id": 1, "cash": 0, "receivable": 68000, "due_from_bank": 0},
        {"id": 2, "cash": 20000, "receivable": 0, "due_from_bank": 2000},
    ]


@pytest.mark.rule("R31")
def test_no_help_moves_when_the_loan_would_be_below_the_minimum(tmp_path: Path) -> None:
    city = two_borrowers(tmp_path, [0] * 6 + [300])
    city.step()
    # Shop 2 empties bank 2 (5000 help, 30000 loan). Factory 4 then wants 900: bank 2 has 0,
    # help would be 900, amount = min(900, 0 + 900) = 900 < 1000: no loan and no help.
    assert with_reason(city, "interbank") == [("bank1", "bank2", 5000)]
    assert with_reason(city, "loan") == [("bank2", "b2", 30000)]
    assert business(city.state(), FACTORY_X4)["loan"] is None
    assert bank(city.state(), 1)["due_from_bank"] == 5000


@pytest.mark.rule("R44")
def test_a_later_borrower_sees_the_banks_after_the_first_and_the_position_adds_up(
    tmp_path: Path,
) -> None:
    city = two_borrowers(tmp_path, [0] * 6 + [2000])
    city.step()
    # Factory 4 wants 6000 from bank 2, which holds 0 after shop 2's loan. Bank 1 holds 70000,
    # so help = min(6000, 70000 - 20000) = 6000. net = 5000 + 6000 sent by bank 1.
    assert with_reason(city, "interbank") == [("bank1", "bank2", 5000), ("bank1", "bank2", 6000)]
    assert with_reason(city, "loan") == [("bank2", "b2", 30000), ("bank2", "b4", 6000)]
    assert banks_of(city) == [
        {"id": 1, "cash": 64000, "receivable": 0, "due_from_bank": 11000},
        {"id": 2, "cash": 0, "receivable": 36000, "due_from_bank": 0},
    ]


@pytest.mark.rule("R31")
def test_a_watch_business_borrows_one_times_revenue_from_its_bank(tmp_path: Path) -> None:
    city = staffed_factory(tmp_path, factory=500, bank=100000)

    def setup(state: dict) -> None:
        business(state, FACTORY_3).update(credit="watch", bank=2, revenue=[0] * 6 + [5000])

    city = edit(city, tmp_path, setup)
    city.step()
    # want = 1 * 5000 from bank 2 (25000). installment = (5000 + 5) // 6 = 834.
    assert with_reason(city, "loan") == [("bank2", "b3", 5000)]
    loan = business(city.state(), FACTORY_3)["loan"]
    assert (loan["principal"], loan["installment"], loan["bank"]) == (5000, 834, 2)


@pytest.mark.rule("R32")
def test_a_bank_2_loan_pays_2_percent_to_bank2(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, shop=5000, bank=10000)
    city = edit(city, tmp_path, lambda s: set_loan(s, SHOP_2, 6000, 6000, next_due=1))
    city.step()
    # installment = 6000 // 6 = 1000, interest = 6000 * 2 // 100 = 120.
    paid = [(e[2], e[3]) for e in entries(city, 1) if e[1] == "bank2"]
    assert paid == [(1000, "loan_principal"), (120, "loan_interest")]
    loan = business(city.state(), SHOP_2)["loan"]
    assert (loan["outstanding"], loan["next_due"]) == (5000, 8)
    assert bank(city.state(), 2) == {"id": 2, "cash": 2500 + 1120, "receivable": 5000,
                                     "due_from_bank": 0}  # fmt: skip


@pytest.mark.rule("R32")
def test_a_bank_1_loan_pays_1_percent_and_the_last_payment_removes_it(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, factory=5000, bank=10000)
    city = edit(city, tmp_path, lambda s: set_loan(s, FACTORY_3, 4000, 500, next_due=1))
    city.step()
    # part = min(1000, 500) = 500, interest = 500 * 1 // 100 = 5.
    assert with_reason(city, "loan_principal") == [("b3", "bank1", 500)]
    assert with_reason(city, "loan_interest") == [("b3", "bank1", 5)]
    assert business(city.state(), FACTORY_3)["loan"] is None
    assert [b["receivable"] for b in banks_of(city)] == [0, 0]
    assert bank(city.state(), 1)["cash"] == 7500 + 505


@pytest.mark.rule("R33")
def test_first_default_seizes_for_the_lender_and_moves_to_the_other_bank(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, shop=100, bank=10000)

    def setup(state: dict) -> None:
        set_loan(state, SHOP_2, 6000, 4000, next_due=1)
        business(state, SHOP_2)["loan"]["missed"] = 1

    city = edit(city, tmp_path, setup)
    city.step()
    # due = 1000 + 4000 * 2 // 100 = 1080 > 100. Seized 100 to bank 2, 3900 written off.
    assert with_reason(city, "loan_seizure") == [("b2", "bank2", 100)]
    assert [(e["type"], e["amount"]) for e in city.events() if e["building"] == SHOP_2] == [
        ("loan_payment_missed", 1080),
        ("loan_default", 3900),
        ("moved_bank", 1),
    ]
    shop = business(city.state(), SHOP_2)
    assert (shop["loan"], shop["credit"], shop["bank"], shop["status"]) == (
        None,
        "watch",
        1,
        "active",
    )
    assert bank(city.state(), 2)["receivable"] == 0


@pytest.mark.rule("R33")
def test_second_default_is_final_and_the_bank_stays(tmp_path: Path) -> None:
    seed = seed_without_fire(2, [2, 3])
    city = make_city(tmp_path, SMALL, [citizen(1, HOME_1)], bank=100000, seed=seed)

    def setup(state: dict) -> None:
        employ(state, 1, FACTORY_3)
        business(state, FACTORY_3).update(credit="watch", bank=2, revenue=[1000] * 7)
        set_loan(state, FACTORY_3, 6000, 4000, next_due=1)
        business(state, FACTORY_3)["loan"]["missed"] = 1

    city = edit(city, tmp_path, setup)
    city.step(2)
    # Cash 0: nothing seized, all 4000 written off. No move, and no new loan on days 1 and 2
    # although the factory is short of its wages and has revenue.
    loan_events = [e for e in city.events() if e["type"].startswith("loan")]
    assert [(e["type"], e["building"], e["amount"]) for e in loan_events] == [
        ("loan_payment_missed", 3, 1080),
        ("loan_default", 3, 4000),
    ]
    assert events_of(city, "moved_bank") == []
    assert with_reason(city, "loan") == []
    factory = business(city.state(), FACTORY_3)
    assert (factory["credit"], factory["bank"], factory["loan"]) == ("defaulted", 2, None)


@pytest.mark.rule("R34")
def test_each_bank_counts_only_its_own_loans(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, factory=5000, bank=100000)

    def setup(state: dict) -> None:
        set_loan(state, SHOP_2, 6000, 6000, next_due=8)
        set_loan(state, FACTORY_3, 4000, 4000, next_due=1)

    city = edit(city, tmp_path, setup)
    city.step()
    # The factory pays bank 1 1000 + 40. The shop's loan with bank 2 is not due.
    assert banks_of(city) == [
        {"id": 1, "cash": 75000 + 1040, "receivable": 3000, "due_from_bank": 0},
        {"id": 2, "cash": 25000, "receivable": 6000, "due_from_bank": 0},
    ]


@pytest.mark.rule("R36")
def test_liquidation_closes_the_loan_with_its_bank_and_moves_the_business(tmp_path: Path) -> None:
    city = make_city(tmp_path, SMALL, shop=3000, bank=10000)

    def setup(state: dict) -> None:
        set_stock(state, FACTORY_3, 20)
        business(state, FACTORY_3)["broke_days"] = 13
        set_loan(state, FACTORY_3, 2000, 2000, next_due=8)

    city = edit(city, tmp_path, setup)
    city.step()
    # The shop buys 12 units for 3000. 2000 is seized for bank 1, 1000 goes to the treasury.
    assert with_reason(city, "loan_seizure") == [("b3", "bank1", 2000)]
    assert with_reason(city, "liquidation") == [("b3", "treasury", 1000)]
    assert [(e["type"], e["amount"]) for e in city.events() if e["building"] == FACTORY_3] == [
        ("loan_default", 0),
        ("moved_bank", 2),
        ("bankrupt", None),
    ]
    factory = business(city.state(), FACTORY_3)
    assert (factory["status"], factory["credit"], factory["bank"]) == ("bankrupt", "watch", 2)


@pytest.mark.rule("R45")
@pytest.mark.parametrize(
    ("principal", "paid_back"),
    [
        (60000, 0),  # bank 2 holds 10000 + 1200 = 11200, not above 20000: nothing
        (120000, 2400),  # 20000 + 2400 = 22400: pays the 2400 above the floor
        (180000, 5000),  # 30000 + 3600 = 33600: pays all it owes, 5000
    ],
)
def test_settlement_pays_back_what_is_above_the_floor(
    tmp_path: Path, principal: int, paid_back: int
) -> None:
    seed = seed_without_fire(2, [2, 3, 4])
    city = make_city(
        tmp_path,
        X,
        [citizen(1, 1)],
        bank=100000,
        seed=seed,
        business_cash=[{"row": 2, "col": 2, "cash": 40000}],
    )

    def setup(state: dict) -> None:
        employ(state, 1, SHOP_X2)
        business(state, SHOP_X2)["revenue"] = [0, 0, 0, 0, 0, 4000, 6000]
        set_loan(state, FACTORY_X4, principal, principal, next_due=2)

    city = edit(city, tmp_path, setup)
    city.step(2)
    # Day 1: bank 1 helps bank 2 with 5000 for shop 2's loan; bank 2 is left with 0.
    # Day 2, step 5: factory 4 pays bank 2 principal // 6 plus 2 percent. Step 5a settles.
    back = [("bank2", "bank1", paid_back)] if paid_back else []
    assert with_reason(city, "interbank") == [("bank1", "bank2", 5000), *back]
    first, second = banks_of(city)
    assert (first["cash"], first["due_from_bank"]) == (70000 + paid_back, 5000 - paid_back)
    assert second["due_from_bank"] == 0
    assert [e["day"] for e in city.ledger() if e["reason"] == "interbank"] == [1] + [2] * bool(
        paid_back
    )


@pytest.mark.rule("EX")
def test_cr2_expected_hashes_ledger_events_and_state(tmp_path: Path) -> None:
    want = json.loads((SPEC / "changes" / "CR2-expected.json").read_text(encoding="utf-8"))
    tiny = SPEC / "examples" / "tiny"
    city = City.from_files(tiny / "map.json", tiny / "citizens.json", want["seed"])
    for day in range(want["days"] + 1):
        if day > 0:
            city.step()
        assert city.state_hash() == want["hashes"][str(day)], f"hash differs on day {day}"
    assert city.ledger() == want["ledger"]
    assert city.events() == want["events"]
    assert city.state() == want["state"]
