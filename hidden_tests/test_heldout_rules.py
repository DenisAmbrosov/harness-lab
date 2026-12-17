"""(a) Held-out rule scenarios. Expected values come from the stage's scenarios.json (reference).

The scenarios of a stage are the keys of that file: every scenario introduced up to that stage
that still applies to its state (generate_fixtures.py decides and lists what it dropped).
"""

import json
from pathlib import Path
from typing import Any

import pytest
from city import City
from scenario_kit import Scenario, run_scenario, select
from scenarios import all_scenarios
from stage import SAVE_V2, STAGE, fixtures_dir

EXPECTED: dict[str, dict[str, Any]] = json.loads(
    (fixtures_dir() / "scenarios.json").read_text(encoding="utf-8")
)
V1_SAVES: dict[str, str] = (
    json.loads((fixtures_dir() / "v1_saves.json").read_text(encoding="utf-8"))
    if (fixtures_dir() / "v1_saves.json").exists()
    else {}
)


def cases() -> list[Any]:
    return [
        pytest.param(
            sc,
            id=sc.id,
            marks=[
                pytest.mark.tier(sc.tier),
                pytest.mark.rule(sc.rule),
                pytest.mark.kind("rule"),
                pytest.mark.stage(sc.stage),
            ],
        )
        for sc in all_scenarios()
        if sc.id in EXPECTED
    ]


@pytest.mark.parametrize("sc", cases())
def test_scenario(sc: Scenario, tmp_path: Path) -> None:
    save_format = 2 if STAGE >= SAVE_V2 else 1
    run = run_scenario(City, sc, tmp_path, V1_SAVES.get(sc.id), save_format)
    for selector, want in EXPECTED[sc.id].items():
        got = select(run, selector)
        assert got == want, f"{sc.id} {selector}: got {got!r:.300} want {want!r:.300}"
