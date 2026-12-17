"""CR5: save format 2 (R41, R42) and format 1 files of the first release (R49, I12).

The worked example of CR5.md is in spec/changes: CR5-save-v1.json (a format 1 file of
examples/tiny/ with seed 42 after day 12), CR5-expected.json and CR5-save-v2.json.
"""

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from city import City
from citykit import EVENT_COLUMNS, LEDGER_COLUMNS, format_2_text, person

pytestmark = pytest.mark.tier(4)

SPEC = Path(__file__).resolve().parents[2] / "spec"
CHANGES = SPEC / "changes"
TINY = SPEC / "examples" / "tiny"

Json = dict[str, Any]


def tiny(days: int) -> City:
    city = City.from_files(TINY / "map.json", TINY / "citizens.json", 42)
    city.step(days)
    return city


def dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def saved_of(city: City) -> Json:
    return {"events": city.events(), "ledger": city.ledger(), "state": city.state()}


def write(path: Path, value: Any) -> Path:
    path.write_text(dumps(value), encoding="utf-8")
    return path


def first_release() -> Json:
    return json.loads((CHANGES / "CR5-save-v1.json").read_text(encoding="utf-8"))


def expected() -> Json:
    return json.loads((CHANGES / "CR5-expected.json").read_text(encoding="utf-8"))


def load_first_release(tmp_path: Path, change: Any = None) -> City:
    """CR5-save-v1.json, optionally with non-cash fields of its state changed by hand."""
    saved = first_release()
    if change is not None:
        change(saved["state"])
    return City.load(write(tmp_path / "v1.json", saved))


def old_citizen(state: Json, cid: int) -> Json:
    return next(c for c in state["citizens"] if c["id"] == cid)


# --- R41: the format 2 file ---


@pytest.mark.rule("R41")
def test_save_writes_the_five_keys_and_one_row_per_entry(tmp_path: Path) -> None:
    city = tiny(5)
    city.save(tmp_path / "save.json")
    saved = json.loads((tmp_path / "save.json").read_bytes())
    assert sorted(saved) == ["events", "format", "hash", "ledger", "state"]
    assert saved["format"] == 2
    assert saved["hash"] == city.state_hash()
    assert saved["state"] == city.state()
    assert saved["ledger"]["columns"] == ["day", "from", "to", "amount", "reason"]
    assert saved["events"]["columns"] == [
        "day", "type", "citizen", "building", "row", "col", "amount",
    ]  # fmt: skip
    # One row per entry, oldest first, the values in the order of columns.
    ledger, events = city.ledger(), city.events()
    assert len(saved["ledger"]["rows"]) == len(ledger)
    assert len(saved["events"]["rows"]) == len(events)
    assert saved["ledger"]["rows"][0] == [
        ledger[0]["day"], ledger[0]["from"], ledger[0]["to"], ledger[0]["amount"],
        ledger[0]["reason"],
    ]  # fmt: skip
    assert saved["ledger"]["rows"] == [[e[k] for k in LEDGER_COLUMNS] for e in ledger]
    assert saved["events"]["rows"] == [[e[k] for k in EVENT_COLUMNS] for e in events]


@pytest.mark.rule("R41")
def test_file_bytes_are_compact_sorted_json_and_its_sha256_is_not_the_hash(
    tmp_path: Path,
) -> None:
    city = tiny(6)
    city.save(tmp_path / "save.json")
    data = (tmp_path / "save.json").read_bytes()
    assert data == format_2_text(saved_of(city)).encode("utf-8")
    assert data == dumps(json.loads(data)).encode("utf-8")
    assert hashlib.sha256(data).hexdigest() != city.state_hash()


@pytest.mark.rule("R41")
def test_loads_a_format_2_file_written_by_another_engine(tmp_path: Path) -> None:
    city = tiny(7)
    path = tmp_path / "foreign.json"
    path.write_text(format_2_text(saved_of(city)), encoding="utf-8")
    loaded = City.load(path)
    assert loaded.state() == city.state()
    assert loaded.ledger() == city.ledger()
    assert loaded.events() == city.events()
    assert loaded.state_hash() == city.state_hash()


@pytest.mark.rule("R41")
def test_rows_are_read_by_the_names_in_columns(tmp_path: Path) -> None:
    """R41 item 1: the columns of a file that was not written by this engine may come in
    another order. The hash covers the entries, not the order of the columns."""
    city = tiny(5)
    file = json.loads(format_2_text(saved_of(city)))
    for part in ("ledger", "events"):
        columns = list(reversed(file[part]["columns"]))
        file[part] = {
            "columns": columns,
            "rows": [list(reversed(row)) for row in file[part]["rows"]],
        }
    loaded = City.load(write(tmp_path / "reordered.json", file))
    assert loaded.ledger() == city.ledger()
    assert loaded.events() == city.events()
    assert loaded.state_hash() == city.state_hash()


@pytest.mark.rule("R42")
def test_saving_the_same_city_twice_gives_the_same_bytes(tmp_path: Path) -> None:
    city = tiny(8)
    city.save(tmp_path / "first.json")
    City.load(tmp_path / "first.json").save(tmp_path / "second.json")
    data = (tmp_path / "first.json").read_bytes()
    assert json.loads(data)["format"] == 2
    assert (tmp_path / "second.json").read_bytes() == data


@pytest.mark.rule("R42")
def test_resume_from_a_format_2_file_gives_the_same_hashes(tmp_path: Path) -> None:
    straight, resumed = tiny(3), tiny(3)
    resumed.save(tmp_path / "day3.json")
    assert json.loads((tmp_path / "day3.json").read_bytes())["format"] == 2
    resumed = City.load(tmp_path / "day3.json")
    for _ in range(7):
        straight.step()
        resumed.step()
        assert resumed.state_hash() == straight.state_hash()


@pytest.mark.rule("R41")
@pytest.mark.parametrize("change", ["hash", "state", "format"])
def test_load_refuses_a_wrong_hash_a_changed_state_and_format_3(
    change: str, tmp_path: Path
) -> None:
    city = tiny(5)
    city.save(tmp_path / "save.json")
    assert City.load(tmp_path / "save.json").state_hash() == city.state_hash()
    file = json.loads((tmp_path / "save.json").read_bytes())
    if change == "hash":
        file["hash"] = "0" * 64
    elif change == "state":  # still a valid city, but the hash is the one of the old state
        first = file["state"]["citizens"][0]
        first["hunger"] += 1 if first["hunger"] < 100 else -1
    else:
        file["format"] = 3
    with pytest.raises(ValueError):
        City.load(write(tmp_path / "bad.json", file))


# --- R49 and I12: the worked example ---


@pytest.mark.rule("R49")
def test_first_release_file_is_converted_as_in_the_worked_example(tmp_path: Path) -> None:
    want = expected()
    city = City.load(CHANGES / "CR5-save-v1.json")
    assert city.state() == want["state"]
    assert city.state_hash() == want["hashes"]["12"]
    for day in range(13, 21):
        city.step()
        assert city.state_hash() == want["hashes"][str(day)], f"day {day}"


@pytest.mark.rule("R49")
def test_converted_city_saves_as_cr5_save_v2_and_loads_the_same(tmp_path: Path) -> None:
    city = City.load(CHANGES / "CR5-save-v1.json")
    city.save(tmp_path / "now.json")
    assert (tmp_path / "now.json").read_bytes() == (CHANGES / "CR5-save-v2.json").read_bytes()
    again = City.load(tmp_path / "now.json")  # I12
    assert again.state_hash() == city.state_hash()


@pytest.mark.rule("R49")
def test_conversion_renames_the_bank_in_the_ledger_and_keeps_events(tmp_path: Path) -> None:
    old = first_release()
    city = City.load(CHANGES / "CR5-save-v1.json")

    def renamed(entry: Json) -> Json:
        entry = dict(entry)
        for side in ("from", "to"):
            if entry[side] == "bank":
                entry[side] = "bank1"
        return entry

    assert city.ledger() == [renamed(e) for e in old["ledger"]]
    assert ("outside", "bank1", 100000, "opening") in [
        (e["from"], e["to"], e["amount"], e["reason"]) for e in city.ledger()
    ]
    assert city.events() == old["events"]  # the old rent_missed keeps amount null


# --- R49: single rules on hand-changed format 1 files ---


@pytest.mark.rule("R49")
def test_rent_debt_is_missed_rent_times_the_rent_of_the_home(tmp_path: Path) -> None:
    def change(state: Json) -> None:
        old_citizen(state, 4)["missed_rent"] = 2  # home 4 at (3,1)
        old_citizen(state, 6)["missed_rent"] = 1  # home 8 at (6,2), built after day 0
        old_citizen(state, 1)["missed_rent"] = 1  # home 1 at (1,1)

    state = load_first_release(tmp_path, change).state()
    # The park is at (1,4). Home 4 is 2 + 3 = 5 away and home 8 is 5 + 2 = 7 away: no park
    # within 3, rent 1400. Home 1 is 0 + 3 = 3 away: rent 1400 + 200 = 1600. No fee is added.
    assert person(state, 4)["rent_debt"] == 2 * 1400
    assert person(state, 6)["rent_debt"] == 1 * 1400
    assert person(state, 1)["rent_debt"] == 1 * 1600
    assert person(state, 3)["rent_debt"] == 0  # missed_rent 0 in the file
    assert all("missed_rent" not in c for c in state["citizens"])


@pytest.mark.rule("R49")
def test_homeless_citizen_gets_no_rent_but_keeps_the_week(tmp_path: Path) -> None:
    def change(state: Json) -> None:
        old = old_citizen(state, 7)  # evicted under the first rules: no home, no job
        old.update(home=None, job=None, hired_day=None, missed_rent=1)

    state = load_first_release(tmp_path, change).state()
    homeless = person(state, 7)
    # Not housed: rent_due null and rent_debt 0, whatever missed_rent was.
    assert homeless["rent_due"] is None
    assert homeless["rent_debt"] == 0
    # The week is read from the ledger: wages of 900 net plus 100 tax on days 8 to 12.
    assert (homeless["week_gross"], homeless["week_tax"]) == (5000, 500)
    # commute (5) is not null, so travel is "walk"; commute itself is copied.
    assert (homeless["commute"], homeless["travel"]) == (5, "walk")
    # D = 12: the next day after 12 divisible by 7 is 14, for every housed citizen.
    assert [c["rent_due"] for c in state["citizens"] if c["id"] != 7] == [14] * 6


@pytest.mark.rule("R49")
def test_travel_is_walk_exactly_when_commute_is_set(tmp_path: Path) -> None:
    def change(state: Json) -> None:
        old_citizen(state, 1)["commute"] = None  # not present on day 12
        old_citizen(state, 4)["commute"] = 9

    state = load_first_release(tmp_path, change).state()
    assert (person(state, 1)["commute"], person(state, 1)["travel"]) == (None, None)
    assert (person(state, 4)["commute"], person(state, 4)["travel"]) == (9, "walk")
    assert (person(state, 6)["commute"], person(state, 6)["travel"]) == (None, None)
    assert state["bus_off_day"] == 0


@pytest.mark.rule("R49")
def test_banks_credit_and_loans_after_conversion(tmp_path: Path) -> None:
    old = first_release()

    def change(state: Json) -> None:
        factory = next(b for b in state["businesses"] if b["id"] == 3)
        factory["credit"] = "defaulted"  # defaulted under the first rules, no loan

    state = load_first_release(tmp_path, change).state()
    assert "bank" not in state
    assert state["banks"] == [
        {"id": 1, "cash": 86260, "receivable": 13740, "due_from_bank": 0},
        {"id": 2, "cash": 0, "receivable": 0, "due_from_bank": 0},
    ]
    by_id = {b["id"]: b for b in state["businesses"]}
    assert by_id[3]["credit"] == "defaulted"  # credit stays as it is
    assert [by_id[i]["bank"] for i in (3, 5, 7)] == [1, 1, 1]  # odd ids
    old_loans = {b["id"]: b["loan"] for b in old["state"]["businesses"]}
    for bid in (5, 7):
        assert by_id[bid]["loan"] == {**copy.deepcopy(old_loans[bid]), "bank": 1}
