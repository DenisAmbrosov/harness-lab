"""Markers and the shared main-map runs. Hidden: never copied into an agent workspace."""

from collections.abc import Callable

import pytest
from main_runs import MainRun, run_main


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "tier(n): rule tier from CITY.md section 4 (1, 2 or 3)")
    config.addinivalue_line("markers", "rule(name): the rule a test checks, e.g. R12")
    config.addinivalue_line(
        "markers", "kind(name): rule, compare, invariant, liveness, determinism or resume"
    )
    config.addinivalue_line(
        "markers", "stage(n): the stage that introduced the test (1, or k+1 for CR k)"
    )


_RUNS: dict[int, MainRun] = {}


@pytest.fixture(scope="session")
def main_run() -> Callable[[int], MainRun]:
    """main_run(seed): the engine under test on the main map for 120 days, run once per seed."""

    def get(seed: int) -> MainRun:
        if seed not in _RUNS:
            _RUNS[seed] = run_main(seed)
        return _RUNS[seed]

    return get
