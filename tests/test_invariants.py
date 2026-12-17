"""Section 9, I1-I7: checked after loading and after every day, 120 days on the main map.

Uses only the engine contract (state() and ledger()), like the hidden tests.
"""

from typing import Any

import pytest
from city import City
from city.constants import (
    FACTORY_JOBS,
    FACTORY_STOCK_MAX,
    HOME_CAPACITY,
    PRICE_MAX,
    PRICE_MIN,
    ROAD_MAX,
    SHOP_JOBS,
)
from city_builders import SPEC

MAIN = SPEC / "maps" / "main"
DAYS = 120


def balances(state: dict[str, Any]) -> dict[str, int]:
    """Cash of every account in the state, by ledger name (G5)."""
    cash = {
        "outside": state["outside"]["cash"],
        "treasury": state["treasury"]["cash"],
        "bank": state["bank"]["cash"],
    }
    cash.update({f"b{b['id']}": b["cash"] for b in state["businesses"]})
    cash.update({f"c{c['id']}": c["cash"] for c in state["citizens"]})
    return cash


class LedgerSums:
    """Running ledger balances, fed only the entries added since the last check (I3)."""

    def __init__(self) -> None:
        self.seen = 0
        self.sums: dict[str, int] = {}

    def update(self, ledger: list[dict[str, Any]]) -> None:
        for entry in ledger[self.seen :]:
            assert entry["amount"] >= 1, entry
            self.sums[entry["from"]] = self.sums.get(entry["from"], 0) - entry["amount"]
            self.sums[entry["to"]] = self.sums.get(entry["to"], 0) + entry["amount"]
        self.seen = len(ledger)


def check_money(state: dict[str, Any], sums: LedgerSums) -> None:
    cash = balances(state)
    assert sum(cash.values()) == 0  # I1, outside included
    assert all(v >= 0 for k, v in cash.items() if k != "outside")  # I2
    for account, amount in cash.items():  # I3
        assert amount == sums.sums.get(account, 0), account
    assert set(sums.sums) <= set(cash)


def check_capacity(state: dict[str, Any]) -> None:
    homes = {h["id"] for h in state["homes"]}
    places = {
        b["id"]: SHOP_JOBS if b["type"] == "shop" else FACTORY_JOBS for b in state["businesses"]
    }
    active = {b["id"] for b in state["businesses"] if b["status"] == "active"}
    residents: dict[int, int] = {}
    workers: dict[int, int] = {}
    for c in state["citizens"]:
        if c["home"] is not None:
            assert c["home"] in homes
            residents[c["home"]] = residents.get(c["home"], 0) + 1
        if c["job"] is not None:
            assert c["job"] in active
            assert c["status"] == "active" and c["home"] is not None
            workers[c["job"]] = workers.get(c["job"], 0) + 1
    assert all(n <= HOME_CAPACITY for n in residents.values())  # I4
    assert all(n <= places[b] for b, n in workers.items())


def check_goods_and_loans(state: dict[str, Any]) -> None:
    receivable = 0
    for b in state["businesses"]:
        assert b["produced"] + b["bought"] == b["sold"] + b["lost"] + b["stock"]  # I5
        if b["status"] == "bankrupt":
            assert (b["stock"], b["cash"], b["loan"]) == (0, 0, None)
        if b["loan"] is not None:
            assert 0 < b["loan"]["outstanding"] <= b["loan"]["principal"]  # I6
            receivable += b["loan"]["outstanding"]
        if b["type"] == "shop":
            assert PRICE_MIN <= b["price"] <= PRICE_MAX  # I7
        else:
            assert b["stock"] <= FACTORY_STOCK_MAX
    assert state["bank"]["receivable"] == receivable


def check_ranges(state: dict[str, Any]) -> None:
    for c in state["citizens"]:
        assert 0 <= c["hunger"] <= 100 and 0 <= c["happiness"] <= 100  # I7
    for r in state["roads"]:
        assert 0 <= r["condition"] <= ROAD_MAX


def check_all(city: City, sums: LedgerSums) -> None:
    state = city.state()
    sums.update(city.ledger())
    check_money(state, sums)
    check_capacity(state)
    check_goods_and_loans(state)
    check_ranges(state)


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_invariants_hold_every_day(seed: int) -> None:
    city = City.from_files(MAIN / "map.json", MAIN / "citizens.json", seed)
    sums = LedgerSums()
    check_all(city, sums)
    for _ in range(DAYS):
        city.step()
        check_all(city, sums)


def test_main_map_exercises_the_hard_rules() -> None:
    """The invariant runs are only worth something if loans, closures and failures happen."""
    city = City.from_files(MAIN / "map.json", MAIN / "citizens.json", 1)
    city.step(DAYS)
    kinds = {e["type"] for e in city.events()}
    wanted = {"loan_issued", "road_closed", "road_repaired", "bankrupt", "evicted", "departed"}
    assert wanted <= kinds
