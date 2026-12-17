"""tools/score_generic.py: the checks any engine on the interface must pass.

A toy engine on the interface, with one bug at a time, must fail exactly the checks that bug
breaks. The reference engine passes everything (short runs here; the full 365 days are in
runs/reference/score_generic.json).
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import score_generic  # noqa: E402

SHORT = {"seeds": (1, 2), "days": 12, "save_day": 5, "resume_to": 8}

TOY = '''
import json

BUG = {bug!r}
BUILT = [0]


class City:
    """Homes 1-2, a shop 3 and a factory 4; two citizens who earn and spend 10 cents a day."""

    def __init__(self, data):
        self.data = data

    @classmethod
    def from_files(cls, map_path, citizens_path, seed):
        BUILT[0] += 1
        data = {{
            "day": 0, "seed": seed,
            "homes": [{{"id": 1}}, {{"id": 2}}],
            "businesses": [{{"id": 3, "type": "shop", "cash": 500}},
                           {{"id": 4, "type": "factory", "cash": 500}}],
            "citizens": [{{"id": 1, "home": 1, "job": 3, "cash": 50}},
                         {{"id": 2, "home": 2, "job": 4, "cash": 50}}],
            "treasury": {{"cash": 100}},
            "banks": [{{"id": 1, "cash": 1000}}],
            "outside": {{"cash": 0}},
        }}
        if BUG == "global":
            data["seed"] += BUILT[0]
        return cls(data)

    def step(self, days=1):
        for _ in range(days):
            d = self.data
            d["day"] += 1
            if BUG == "crash" and d["day"] == 4:
                raise RuntimeError("boom")
            shop, factory = d["businesses"]
            for c, b in zip(d["citizens"], (shop, factory)):
                b["cash"] -= 10
                c["cash"] += 10
                c["cash"] -= 10
                d["outside"]["cash"] += 10
                d["outside"]["cash"] -= 10
                b["cash"] += 10
            if BUG == "leak" and d["day"] == 6:
                d["treasury"]["cash"] -= 1
            if BUG == "hash" and hash("city") % 2:
                shop["cash"] -= 1
                factory["cash"] += 1
            if BUG == "invalid" and d["day"] == 3:
                d["citizens"][0]["job"] = 99
            if BUG == "negative" and d["day"] == 7:
                d["citizens"][0]["cash"] -= 60
                d["treasury"]["cash"] += 60

    def state(self):
        return json.loads(json.dumps(self.data))

    def save(self, path):
        with open(path, "w") as f:
            json.dump(self.data, f)

    @classmethod
    def load(cls, path):
        with open(path) as f:
            data = json.load(f)
        if BUG == "resume":
            data["citizens"][1]["job"] = None
        return cls(data)
'''


def _toy(tmp_path: Path, bug: str) -> Path:
    root = tmp_path / f"toy-{bug}"
    (root / "city").mkdir(parents=True)
    (root / "city" / "__init__.py").write_text(TOY.format(bug=bug))
    return root


def _failed(result: dict) -> set[str]:  # type: ignore[type-arg]
    return {check for check, value in result["checks"].items() if value["failed"]}


@pytest.mark.parametrize(
    ("bug", "caught"),
    [
        ("none", set()),
        ("leak", {"money"}),
        ("hash", {"determinism"}),  # hash("city") depends on PYTHONHASHSEED
        ("global", {"determinism", "resume"}),  # the second city in a process differs
        ("resume", {"resume"}),
        ("invalid", {"valid"}),
        ("negative", {"valid"}),
        ("crash", {"runs", "resume"}),
    ],
)
def test_each_bug_fails_the_checks_it_breaks(tmp_path: Path, bug: str, caught: set[str]) -> None:
    result = score_generic.score_generic(_toy(tmp_path, bug), "t", tmp_path / "runs", **SHORT)
    assert _failed(result) == caught, result["checks"]
    assert result["total"] == 10
    assert result["passed"] == 10 - sum(len(v["failed"]) for v in result["checks"].values())
    written = json.loads((tmp_path / "runs" / "t" / "score_generic.json").read_text())
    assert written["summary"] == result["summary"]


def test_hash_bug_is_caught_under_a_different_hash_seed(tmp_path: Path) -> None:
    result = score_generic.score_generic(_toy(tmp_path, "hash"), "t", tmp_path / "runs", **SHORT)
    reasons = result["checks"]["determinism"]["failed"].values()
    assert all(r.startswith("PYTHONHASHSEED 12345 vs 0: state differs on day 1") for r in reasons)


def test_reference_passes_every_check(tmp_path: Path) -> None:
    result = score_generic.score_generic(
        ROOT / "reference",
        "reference",
        tmp_path / "runs",
        seeds=(1,),
        days=30,
        save_day=10,
        resume_to=20,
    )
    assert (result["passed"], result["total"]) == (5, 5), result["checks"]
    assert result["city_file"] == str((ROOT / "reference" / "city" / "__init__.py").resolve())
    assert result["per_seed"]["1"]["money_at_load"] == 0  # opening balances came from outside


def test_engine_scored_is_never_the_reference_by_accident(tmp_path: Path) -> None:
    """A folder whose city/ is broken must not import our engine instead (it is on the path)."""
    root = tmp_path / "half"
    (root / "city").mkdir(parents=True)
    (root / "city" / "__init__.py").write_text("raise ImportError('not written yet')\n")
    result = score_generic.score_generic(root, "t", tmp_path / "runs", **SHORT)
    assert result["passed"] == 0
    assert "import" in result["checks"]["runs"]["failed"]["1"]


def test_missing_package_scores_zero(tmp_path: Path) -> None:
    result = score_generic.score_generic(tmp_path, "t", tmp_path / "runs", **SHORT)
    assert (result["passed"], result["total"]) == (0, 10)
    assert result["checks"]["money"]["failed"]["1"] == "city package missing"


def test_money_sums_every_cash_field_and_only_those() -> None:
    state = {
        "outside": {"cash": -70},
        "banks": [{"id": 1, "cash": 30, "receivable": 999}],
        "citizens": [{"id": 1, "cash": 40, "debt": 5, "loan": {"cash_due": 3}}],
    }
    assert score_generic.money(state) == (0, 3)


def test_negative_numbers_are_allowed_only_outside() -> None:
    assert score_generic.negative({"outside": {"cash": -5}, "treasury": {"cash": 0}}) is None
    found = score_generic.negative({"outside": {"cash": 0}, "citizens": [{"id": 1, "cash": -1}]})
    assert found == "state.citizens[0].cash = -1"
