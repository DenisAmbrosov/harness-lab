"""Money and the event log: every cent moves by a transfer that is written down (G5, R2, R12, R16).

The ledger is the only place that holds cash. Citizens and businesses have no cash field of
their own; their cash is the balance of their account here.
"""

from typing import Any

OUTSIDE = "outside"
TREASURY = "treasury"
BANK = "bank"

Entry = dict[str, Any]


def bank_account(bank_id: int) -> str:
    """CR2: bank 1 is "bank1", bank 2 is "bank2"."""
    return f"bank{bank_id}"


def citizen_account(citizen_id: int) -> str:
    """G5: citizen 7 is "c7"."""
    return f"c{citizen_id}"


def business_account(business_id: int) -> str:
    """G5: shop or factory 12 is "b12"."""
    return f"b{business_id}"


class Ledger:
    """R2: an append-only list of transfers, plus the running balance of every account."""

    def __init__(self, entries: list[Entry], balances: dict[str, int]) -> None:
        self.entries = entries
        self.balances = balances

    def cash(self, account: str) -> int:
        """G5: every account starts at 0."""
        return self.balances.get(account, 0)

    def transfer(self, day: int, source: str, target: str, amount: int, reason: str) -> None:
        """R2: move money and append one entry. R16: a transfer of 0 is never made."""
        if amount == 0:
            return
        if amount < 0:
            raise ValueError(f"negative transfer {amount} for {reason}")
        if source != OUTSIDE and self.cash(source) < amount:
            # R34 / I2: no account except outside is ever below zero.
            raise ValueError(f"{source} cannot pay {amount} for {reason}")
        self.balances[source] = self.cash(source) - amount
        self.balances[target] = self.cash(target) + amount
        self.entries.append(
            {"day": day, "from": source, "to": target, "amount": amount, "reason": reason}
        )

    def received_today(self, day: int, account: str, reasons: tuple[str, ...]) -> int:
        """Sum of today's entries paid to `account` with one of `reasons` (used by R30).

        Entries are appended in day order, so today's entries are the tail of the list.
        """
        total = 0
        for entry in reversed(self.entries):
            if entry["day"] != day:
                break
            if entry["to"] == account and entry["reason"] in reasons:
                total += entry["amount"]
        return total


class EventLog:
    """R12: things that happen, in the order they happen. All seven keys are always present."""

    def __init__(self, entries: list[Entry]) -> None:
        self.entries = entries

    def add(
        self,
        day: int,
        kind: str,
        *,
        citizen: int | None = None,
        building: int | None = None,
        row: int | None = None,
        col: int | None = None,
        amount: int | None = None,
    ) -> None:
        self.entries.append(
            {
                "day": day,
                "type": kind,
                "citizen": citizen,
                "building": building,
                "row": row,
                "col": col,
                "amount": amount,
            }
        )
