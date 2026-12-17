"""Write hidden_tests/fixtures/ from the reference engine. Run from the repo root:

    uv run python hidden_tests/generate_fixtures.py [--stage N]     (default: every stage)

Per stage (stage 1 in fixtures/, stage k in fixtures/stage<k>/):

- scenarios.json: for every held-out scenario that applies at the stage, the value of each
  selector. A scenario introduced earlier is dropped at a stage when its edits or selectors name
  a key the stage's state no longer has, or when a selector it requires is empty there. Dropped
  ids and reasons are in dropped.json; a scenario must never be dropped at its own stage.
- v1_saves.json (stage 6): the format 1 save files that "v1" scenarios load (CR5).
- main_seed<N>.json.gz: the main map, seeds 1-5, 120 days. Per day the hash and the hash of each
  part (state, ledger, events), the full state per day, and the ledger and events of day 120.
- main_seed1_day40.json.gz: a reference save file, to check that an engine loads foreign saves.
- saves.json (stage 6): hashes for the format 2 and format 1 save tests.

This is the only file in hidden_tests/ that imports the reference engine.
"""

import argparse
import gzip
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "reference"))
sys.path.insert(0, str(HERE))

from city import City  # noqa: E402
from scenario_kit import Scenario, run_scenario, select, v1_save_text  # noqa: E402
from scenarios import all_scenarios  # noqa: E402
from stage import LATEST, SAVE_V2, fixtures_dir  # noqa: E402

MAIN = ROOT / "spec" / "maps" / "main"
SEEDS = (1, 2, 3, 4, 5)
DAYS = 120
SAVE_SEED, SAVE_DAY = 1, 40
V2_SEED, V2_DAY = 4, 25  # the format 2 save whose bytes are checked
V1_DAYS = 20  # days run after loading the stage 1 save of (SAVE_SEED, SAVE_DAY)


class StagedCity:
    """The reference engine fixed at one stage, with the contract's two constructors."""

    def __init__(self, stage: int) -> None:
        self.stage = stage

    def from_files(self, map_path: Any, citizens_path: Any, seed: int, **kw: Any) -> Any:
        return City.from_files(map_path, citizens_path, seed, **{"stage": self.stage, **kw})

    def load(self, path: Any, **kw: Any) -> Any:
        return City.load(path, **{"stage": self.stage, **kw})


def part_hash(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def one_scenario(engine: StagedCity, sc: Scenario, folder: Path) -> tuple[dict[str, Any], str]:
    """The expected values of one scenario and, for mode "v1", its format 1 save text."""
    v1_text = v1_save_text(City, sc, folder) if sc.mode == "v1" else None
    save_format = 2 if engine.stage >= SAVE_V2 else 1
    run = run_scenario(engine, sc, folder, v1_text, save_format)
    fires = [e for e in run.events if e["type"] == "fire_started"]
    if fires and sc.rule != "R29":
        raise AssertionError(f"unexpected fire {fires}")
    values = {sel: select(run, sel) for sel in sc.check}
    for sel in sc.require:
        if not select(run, sel):
            raise AssertionError(f"{sel} is empty on the reference")
    return values, v1_text or ""


def scenario_fixtures(stage: int) -> tuple[dict[str, Any], dict[str, str], dict[str, str]]:
    scenarios = all_scenarios()
    ids = [sc.id for sc in scenarios]
    duplicates = {i for i in ids if ids.count(i) > 1}
    assert not duplicates, duplicates
    engine = StagedCity(stage)
    out: dict[str, dict[str, Any]] = {}
    v1_saves: dict[str, str] = {}
    dropped: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as tmp:
        for sc in scenarios:
            if not sc.stage <= stage <= sc.last_stage:
                continue
            try:
                out[sc.id], v1_text = one_scenario(engine, sc, Path(tmp) / sc.id)
            except Exception as error:
                if sc.stage == stage:  # broken where it was written: an error, not a drop
                    raise SystemExit(f"stage {stage} {sc.id}: {error!r}") from error
                dropped[sc.id] = repr(error)
                continue
            if v1_text:
                v1_saves[sc.id] = v1_text
    return out, v1_saves, dropped


def main_run(stage: int, seed: int, folder: Path) -> dict[str, Any]:
    city = City.from_files(MAIN / "map.json", MAIN / "citizens.json", seed, stage=stage)
    days: list[dict[str, Any]] = []
    for day in range(DAYS + 1):
        if day:
            city.step()
        state, ledger, events = city.state(), city.ledger(), city.events()
        days.append(
            {
                "hash": city.state_hash(),
                "state_hash": part_hash(state),
                "ledger_hash": part_hash(ledger),
                "events_hash": part_hash(events),
                "state": state,
            }
        )
        if seed == SAVE_SEED and day == SAVE_DAY:
            path = folder / f"main_seed{seed}_day{day}.json.gz"
            with gzip.GzipFile(path, "wb", mtime=0) as handle:
                handle.write(city.save_text().encode("utf-8"))
    return {"seed": seed, "days": days, "ledger": city.ledger(), "events": city.events()}


def save_fixtures(stage: int) -> dict[str, Any]:
    """CR5: the SHA-256 of a format 2 save, and the hashes after loading a stage 1 save."""
    city = City.from_files(MAIN / "map.json", MAIN / "citizens.json", V2_SEED, stage=stage)
    city.step(V2_DAY)
    v2_sha = hashlib.sha256(city.save_text().encode("utf-8")).hexdigest()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "v1.json"
        with gzip.open(fixtures_dir(1) / f"main_seed{SAVE_SEED}_day{SAVE_DAY}.json.gz") as handle:
            path.write_bytes(handle.read())
        old = City.load(path, stage=stage)
    loaded_state = old.state()
    hashes = [old.state_hash()]
    for _ in range(V1_DAYS):
        old.step()
        hashes.append(old.state_hash())
    return {
        "v2": {"seed": V2_SEED, "day": V2_DAY, "sha256": v2_sha},
        "v1": {"seed": SAVE_SEED, "day": SAVE_DAY, "hashes": hashes, "state": loaded_state},
    }


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def generate(stage: int) -> None:
    folder = fixtures_dir(stage)
    folder.mkdir(parents=True, exist_ok=True)
    scenarios, v1_saves, dropped = scenario_fixtures(stage)
    write_json(folder / "scenarios.json", scenarios)
    if stage > 1:
        write_json(folder / "dropped.json", dropped)
    if v1_saves:
        write_json(folder / "v1_saves.json", v1_saves)
    for seed in SEEDS:
        data = json.dumps(main_run(stage, seed, folder), separators=(",", ":")).encode("utf-8")
        with gzip.GzipFile(folder / f"main_seed{seed}.json.gz", "wb", mtime=0) as handle:
            handle.write(data)
    if stage >= SAVE_V2:
        write_json(folder / "saves.json", save_fixtures(stage))
    print(
        f"stage {stage}: {len(scenarios)} scenarios ({len(dropped)} dropped), "
        f"{len(SEEDS)} seeds x {DAYS} days"
    )
    for sid, reason in dropped.items():
        print(f"  dropped {sid}: {reason}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--stage", type=int, choices=range(1, LATEST + 1))
    args = parser.parse_args()
    for stage in [args.stage] if args.stage else range(1, LATEST + 1):
        generate(stage)


if __name__ == "__main__":
    main()
