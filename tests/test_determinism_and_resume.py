"""R25 / I8 determinism and R41, R42 / I9 save, load and resume equivalence."""

import hashlib
from pathlib import Path

import pytest
from city import City
from city_builders import SPEC

MAIN = SPEC / "maps" / "main"
DAYS = 60


def main_city(seed: int) -> City:
    return City.from_files(MAIN / "map.json", MAIN / "citizens.json", seed)


def daily_hashes(city: City, days: int) -> list[str]:
    hashes = []
    for _ in range(days):
        city.step()
        hashes.append(city.state_hash())
    return hashes


def test_two_runs_give_the_same_hash_every_day() -> None:  # R25, I8
    assert daily_hashes(main_city(3), DAYS) == daily_hashes(main_city(3), DAYS)


def test_seed_changes_the_run() -> None:  # G7: the seed feeds the draw
    assert daily_hashes(main_city(1), 20) != daily_hashes(main_city(2), 20)


def test_step_ten_equals_ten_single_steps() -> None:  # section 10
    bulk = main_city(4)
    bulk.step(10)
    single = main_city(4)
    for _ in range(10):
        single.step()
    assert bulk.state_hash() == single.state_hash()
    bulk.step(0)
    assert bulk.state_hash() == single.state_hash()


def test_returned_values_are_copies() -> None:  # section 10
    city = main_city(1)
    city.step(3)
    before = city.state_hash()
    city.state()["citizens"][0]["cash"] = 10**9
    city.ledger()[0]["amount"] = 1
    city.events().clear()
    assert city.state_hash() == before


def test_save_file_is_the_canonical_text(tmp_path: Path) -> None:  # R41
    city = main_city(2)
    city.step(15)
    path = tmp_path / "day15.json"
    city.save(path)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == city.state_hash()
    loaded = City.load(path)
    assert loaded.state() == city.state()
    assert loaded.ledger() == city.ledger()
    assert loaded.events() == city.events()


@pytest.mark.parametrize("save_day", [0, 7, 14, 33])
def test_resume_gives_the_same_hashes(tmp_path: Path, save_day: int) -> None:  # R42, I9
    seed = 5
    straight = main_city(seed)
    expected = daily_hashes(straight, DAYS)

    interrupted = main_city(seed)
    interrupted.step(save_day)
    path = tmp_path / "save.json"
    interrupted.save(path)
    resumed = City.load(path)
    assert daily_hashes(resumed, DAYS - save_day) == expected[save_day:]
