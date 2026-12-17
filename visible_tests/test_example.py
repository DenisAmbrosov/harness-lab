"""CITY.md section 11: the engine reproduces spec/examples/tiny/expected.json exactly."""

import json
from pathlib import Path
from typing import Any

import pytest
from city import City

TINY = Path(__file__).resolve().parent.parent / "spec" / "examples" / "tiny"

pytestmark = [pytest.mark.tier(0), pytest.mark.rule("EX")]


def expected() -> Any:
    return json.loads((TINY / "expected.json").read_text(encoding="utf-8"))


def test_tiny_hashes_for_days_0_to_3() -> None:
    want = expected()
    city = City.from_files(TINY / "map.json", TINY / "citizens.json", want["seed"])
    for day in range(want["days"] + 1):
        if day > 0:
            city.step()
        assert city.state_hash() == want["hashes"][str(day)], f"hash differs on day {day}"


def test_tiny_ledger_events_and_state_after_day_3() -> None:
    want = expected()
    city = City.from_files(TINY / "map.json", TINY / "citizens.json", want["seed"])
    city.step(want["days"])
    assert city.ledger() == want["ledger"]
    assert city.events() == want["events"]
    assert city.state() == want["state"]
