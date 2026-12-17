"""(c) Invariants I1-I7 after loading and after every day of the main-map runs.

Gated on liveness: a city that pays no wages, sells no meals and logs no events keeps every
invariant trivially, so then every invariant test fails.
"""

import pytest
from main_runs import INVARIANTS, SEEDS


def runs(main_run):  # type: ignore[no-untyped-def]
    return [main_run(seed) for seed in SEEDS]


@pytest.mark.kind("liveness")
def test_city_is_alive(main_run, record_property) -> None:  # type: ignore[no-untyped-def]
    dead = [r for r in runs(main_run) if not r.live]
    record_property("dead_seeds", [r.seed for r in dead])
    assert not dead, ", ".join(
        f"seed {r.seed}: {r.wages} wages, {r.sales} meals, {r.events} events" for r in dead
    )


@pytest.mark.kind("invariant")
@pytest.mark.parametrize("name", INVARIANTS)
def test_invariant(name: str, main_run, record_property) -> None:  # type: ignore[no-untyped-def]
    all_runs = runs(main_run)
    dead = [r.seed for r in all_runs if not r.live]
    assert not dead, f"not scored: the city does nothing on seeds {dead}"
    broken = [r.invariant_failures[name] for r in all_runs if name in r.invariant_failures]
    crashed = [f"seed {r.seed} {r.crash}" for r in all_runs if r.crash]
    record_property("first_break", broken[0] if broken else None)
    assert not broken, broken[0]
    assert not crashed, crashed[0]
