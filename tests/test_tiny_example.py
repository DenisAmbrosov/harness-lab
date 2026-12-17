"""Section 11: the engine reproduces spec/examples/tiny/expected.json exactly."""

import json
from typing import Any

from city import City
from city_builders import SPEC

TINY = SPEC / "examples" / "tiny"


def expected() -> Any:
    with open(TINY / "expected.json", encoding="utf-8") as handle:
        return json.load(handle)


def tiny_city(seed: int) -> City:
    return City.from_files(TINY / "map.json", TINY / "citizens.json", seed)


def test_hashes_for_days_0_to_3() -> None:
    want = expected()
    city = tiny_city(want["seed"])
    for day in range(want["days"] + 1):
        if day > 0:
            city.step()
        assert city.state_hash() == want["hashes"][str(day)], f"hash differs on day {day}"


def test_ledger_events_and_state_after_day_3() -> None:
    want = expected()
    city = tiny_city(want["seed"])
    city.step(want["days"])
    assert city.ledger() == want["ledger"]
    assert city.events() == want["events"]
    assert city.state() == want["state"]
