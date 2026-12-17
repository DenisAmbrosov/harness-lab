"""Markers: every test names its tier (1, 2 or 3, CITY.md section 4) and the rule it checks."""

import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "tier(n): rule tier from CITY.md section 4 (1, 2 or 3)")
    config.addinivalue_line("markers", "rule(name): the rule a test checks, e.g. R12")
