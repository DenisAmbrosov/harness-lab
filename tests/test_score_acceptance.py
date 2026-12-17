"""tools/score_acceptance.py: the hidden acceptance checks of a working city.

The checks are judged on synthetic daily rows (one bug at a time fails exactly its check), and
one toy engine goes through the real subprocess worker. The reference engine's full-year values
are in experiment/steps/ACCEPTANCE.md and runs/reference/score_acceptance.json.
"""

import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import score_acceptance as sa  # noqa: E402

DAYS = 365


def _rows(bug: str = "none") -> list[dict[str, Any]]:
    """A healthy year: tax in on Mondays, repairs paid on Fridays, both banks lend on day 3 and
    are paid back on day 10, employment and money steady. `bug` breaks one thing."""
    rows = []
    treasury, banks, employed, inside = 0, {"1": 1000, "2": 1000}, 40, 10_000
    for day in range(DAYS + 1):
        if day and day % 7 == 1 and not (bug == "tax" and day > 60):
            treasury += 50
        if day and day % 7 == 5 and not (bug == "pays" and day > 200):
            treasury -= 20
        if day == 3:
            banks["1"] -= 100
            if bug != "one_bank_idle":
                banks["2"] -= 100
        if day == 10 and bug != "no_repay":
            banks = {k: v + 100 if v < 1000 else v for k, v in banks.items()}
        if bug == "jobs" and day > 300:
            employed = 2
        if bug == "drain":
            inside -= 20
        rows.append(
            {
                "citizens": 50,
                "employed": employed,
                "homeless": 0,
                "staffed": 10,
                "businesses": 13,
                "treasury": treasury,
                "banks": {"1": banks["1"]} if bug == "one_bank" else dict(banks),
                "inside": inside,
            }
        )
    return rows


def _failed(rows: list[dict[str, Any]]) -> set[str]:
    checks, _ = sa.judge(rows, DAYS)
    return {c for c, v in checks.items() if v is not True}


@pytest.mark.parametrize(
    ("bug", "caught"),
    [
        ("none", set()),
        ("tax", {"tax_weekly"}),
        ("pays", {"treasury_pays"}),
        ("one_bank", {"banks_lend"}),
        ("one_bank_idle", {"banks_lend", "loans_repaid"}),
        ("no_repay", {"loans_repaid"}),
        ("jobs", {"jobs_remain"}),
        ("drain", {"money_stays"}),
    ],
)
def test_each_bug_fails_its_check(bug: str, caught: set[str]) -> None:
    assert _failed(_rows(bug)) == caught


def test_a_crash_fails_the_checks_whose_days_were_not_reached() -> None:
    assert _failed(_rows()[:150]) == {"tax_weekly", "treasury_pays", "jobs_remain", "money_stays"}
    checks, _ = sa.judge([], DAYS)
    assert set(checks.values()) == {"not run"}


def test_day_row_reads_the_interface_keys_only() -> None:
    state = {
        "citizens": [
            {"id": 1, "home": 2, "job": 5, "cash": 10},
            {"id": 2, "home": None, "job": None, "cash": 3},
            {"id": 3, "home": 2, "job": 5, "cash": 0},
        ],
        "businesses": [{"id": 5, "type": "shop", "cash": 100}],
        "treasury": {"cash": 7},
        "banks": [{"id": 1, "cash": 50}, {"id": 2, "cash": 40}],
        "outside": {"cash": -210},
    }
    assert sa.day_row(state) == {
        "citizens": 3,
        "employed": 2,
        "homeless": 1,
        "staffed": 1,
        "businesses": 1,
        "treasury": 7,
        "banks": {"1": 50, "2": 40},
        "inside": 210,
    }


TOY = """
class City:
    def __init__(self):
        self.day, self.treasury, self.banks = 0, 0, [1000, 1000]

    @classmethod
    def from_files(cls, map_path, citizens_path, seed):
        return cls()

    def step(self, days=1):
        for _ in range(days):
            self.day += 1
            self.treasury += 5 if self.day % 2 else -3
            self.banks = [b - 1 if self.day % 3 else b + 1 for b in self.banks]

    def state(self):
        return {
            "day": self.day,
            "citizens": [{"id": 1, "home": 1, "job": 2, "cash": 1}],
            "businesses": [{"id": 2, "type": "shop", "cash": 1}],
            "homes": [{"id": 1}],
            "treasury": {"cash": self.treasury},
            "banks": [{"id": i + 1, "cash": c} for i, c in enumerate(self.banks)],
            "outside": {"cash": 0},
        }
"""


def test_a_toy_engine_passes_through_the_worker(tmp_path: Path) -> None:
    root = tmp_path / "toy"
    (root / "city").mkdir(parents=True)
    (root / "city" / "__init__.py").write_text(TOY)
    result = sa.score_acceptance(root, "t", tmp_path / "runs", seeds=(1,))
    assert result["passed"] == result["total"] == len(sa.CHECKS), result["checks"]
    assert (tmp_path / "runs" / "t" / "score_acceptance.json").is_file()
    missing = sa.score_acceptance(tmp_path / "nothing", "m", tmp_path / "runs", seeds=(1,))
    assert missing["passed"] == 0
