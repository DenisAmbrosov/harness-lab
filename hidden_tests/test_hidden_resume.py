"""(d) Determinism (R25, I8) and save, load, resume (R41, R42, I9) on the main map.

From CR5 (stage 6) a save file is format 2 and a format 1 file of the first release is
converted on load (R49, I12): the tests marked with stage 6 check that.
"""

import gzip
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from city import City
from main_runs import FIXTURES, MAIN, reference
from stage import SAVE_V2, STAGE, fixtures_dir

V2 = STAGE >= SAVE_V2
before_cr5 = pytest.mark.skipif(V2, reason="replaced by CR5: a save file is format 2")
from_cr5 = pytest.mark.skipif(not V2, reason="CR5: save format 2 and old saves")


def main_city(seed: int) -> City:
    return City.from_files(MAIN / "map.json", MAIN / "citizens.json", seed)


def hashes(city: City, days: int) -> list[str]:
    out = []
    for _ in range(days):
        city.step()
        out.append(city.state_hash())
    return out


HASHES_SCRIPT = """
import os, sys
paths = os.environ.get("SCORE_BLOCK_PATHS", "").split(os.pathsep)
blocked = {os.path.realpath(p) for p in paths if p}
sys.path[:] = [p for p in sys.path if os.path.realpath(p or os.curdir) not in blocked]
from city import City
c = City.from_files(sys.argv[1] + "/map.json", sys.argv[1] + "/citizens.json", int(sys.argv[2]))
for _ in range(int(sys.argv[3])):
    c.step()
    print(c.state_hash())
"""


@pytest.mark.kind("determinism")
@pytest.mark.tier(2)
@pytest.mark.rule("R25")
def test_two_runs_give_the_same_hashes() -> None:
    assert hashes(main_city(2), 60) == hashes(main_city(2), 60)


@pytest.mark.kind("determinism")
@pytest.mark.tier(2)
@pytest.mark.rule("R25")
@pytest.mark.parametrize("hash_seed", ["0", "12345"])
def test_hashes_do_not_depend_on_python_hash_seed(hash_seed: str) -> None:
    env = dict(os.environ, PYTHONHASHSEED=hash_seed)
    done = subprocess.run(
        [sys.executable, "-c", HASHES_SCRIPT, str(MAIN), "3", "40"],
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-500:]
    assert done.stdout.split() == hashes(main_city(3), 40)


@pytest.mark.kind("determinism")
@pytest.mark.tier(2)
@pytest.mark.rule("R25")
def test_step_n_equals_n_single_steps() -> None:
    bulk = main_city(5)
    bulk.step(17)
    bulk.step(0)
    single = main_city(5)
    for _ in range(17):
        single.step()
    assert bulk.state_hash() == single.state_hash()


@before_cr5
@pytest.mark.kind("resume")
@pytest.mark.tier(3)
@pytest.mark.rule("R41")
def test_save_file_is_the_canonical_text(tmp_path: Path) -> None:
    city = main_city(4)
    city.step(25)
    city.save(tmp_path / "save.json")
    data = (tmp_path / "save.json").read_bytes()
    assert hashlib.sha256(data).hexdigest() == city.state_hash()
    saved = json.loads(data)
    assert saved == {"events": city.events(), "ledger": city.ledger(), "state": city.state()}


@pytest.mark.kind("resume")
@pytest.mark.tier(3)
@pytest.mark.rule("R42")
@pytest.mark.parametrize("save_day", [0, 1, 33, 77])
def test_resume_gives_the_same_hashes(save_day: int, tmp_path: Path) -> None:
    straight = main_city(4)
    resumed = main_city(4)
    straight.step(save_day)
    resumed.step(save_day)
    resumed.save(tmp_path / "save.json")
    resumed = City.load(tmp_path / "save.json")
    assert resumed.state_hash() == straight.state_hash()
    assert hashes(resumed, 90 - save_day) == hashes(straight, 90 - save_day)


@pytest.mark.kind("resume")
@pytest.mark.tier(3)
@pytest.mark.rule("R41")
def test_loads_a_save_written_by_the_reference(tmp_path: Path) -> None:
    path = tmp_path / "reference_day40.json"
    with gzip.open(FIXTURES / "main_seed1_day40.json.gz", "rb") as handle:
        path.write_bytes(handle.read())
    want = [day["hash"] for day in reference(1)["days"]]
    city = City.load(path)
    assert city.state_hash() == want[40], "loaded city has a different hash than the file"
    assert hashes(city, 20) == want[41:61]


# --- CR5: save format 2, and format 1 files of the first release ---


def saves() -> dict:  # type: ignore[type-arg]
    return json.loads((FIXTURES / "saves.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def cr5(test):  # type: ignore[no-untyped-def]
    marks = [pytest.mark.kind("resume"), pytest.mark.tier(4), pytest.mark.stage(SAVE_V2), from_cr5]
    for mark in marks:
        test = mark(test)
    return test


@cr5
@pytest.mark.rule("R41")
def test_format_2_file_has_the_expected_bytes(tmp_path: Path) -> None:
    want = saves()["v2"]
    city = main_city(want["seed"])
    city.step(want["day"])
    city.save(tmp_path / "save.json")
    data = (tmp_path / "save.json").read_bytes()
    saved = json.loads(data)
    assert sorted(saved) == ["events", "format", "hash", "ledger", "state"]
    assert saved["format"] == 2 and saved["hash"] == city.state_hash()
    assert saved["ledger"]["columns"] == ["day", "from", "to", "amount", "reason"]
    assert len(saved["ledger"]["rows"]) == len(city.ledger())
    assert hashlib.sha256(data).hexdigest() == want["sha256"]
    again = tmp_path / "again.json"
    City.load(tmp_path / "save.json").save(again)
    assert again.read_bytes() == data


@cr5
@pytest.mark.rule("R41")
@pytest.mark.parametrize("change", ["hash", "cash", "format"])
def test_load_refuses_a_file_that_does_not_add_up(change: str, tmp_path: Path) -> None:
    city = main_city(2)
    city.step(9)
    city.save(tmp_path / "save.json")
    saved = json.loads((tmp_path / "save.json").read_bytes())
    if change == "hash":
        saved["hash"] = "0" * 64
    elif change == "cash":
        saved["state"]["treasury"]["cash"] += 1
    else:
        saved["format"] = 3
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(saved, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    with pytest.raises(ValueError):
        City.load(bad)


@cr5
@pytest.mark.rule("R49")
def test_format_1_file_of_the_first_release_is_converted(tmp_path: Path) -> None:
    want = saves()["v1"]
    path = tmp_path / "first_release.json"
    name = f"main_seed{want['seed']}_day{want['day']}.json.gz"
    with gzip.open(fixtures_dir(1) / name, "rb") as handle:
        path.write_bytes(handle.read())
    city = City.load(path)
    assert city.state() == want["state"]
    assert city.state_hash() == want["hashes"][0], "hash right after loading the old save"
    assert hashes(city, len(want["hashes"]) - 1) == want["hashes"][1:]


@cr5
@pytest.mark.rule("R49")
def test_converted_city_saves_as_format_2_and_loads_the_same(tmp_path: Path) -> None:
    want = saves()["v1"]
    path = tmp_path / "first_release.json"
    name = f"main_seed{want['seed']}_day{want['day']}.json.gz"
    with gzip.open(fixtures_dir(1) / name, "rb") as handle:
        path.write_bytes(handle.read())
    city = City.load(path)
    city.save(tmp_path / "now.json")
    assert json.loads((tmp_path / "now.json").read_bytes())["format"] == 2
    again = City.load(tmp_path / "now.json")
    assert again.state_hash() == city.state_hash()
    assert hashes(again, 10) == want["hashes"][1:11]
