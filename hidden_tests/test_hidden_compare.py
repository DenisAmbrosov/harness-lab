"""(b) Main map, seeds 1-5, 120 days: state_hash per day against the reference."""

import pytest
from main_runs import SEEDS

pytestmark = pytest.mark.kind("compare")


@pytest.mark.parametrize("seed", SEEDS)
def test_main_map_matches_reference(seed: int, main_run, record_property) -> None:  # type: ignore[no-untyped-def]
    run = main_run(seed)
    found = run.divergence
    if found is None and run.crash is not None:
        found = {"day": run.days_run + 1, "part": "crash", "field": run.crash}
    record_property("divergence", found)
    assert found is None, (
        f"seed {seed}: first divergence on day {found['day']}, {found['part']}: {found['field']}"
    )
