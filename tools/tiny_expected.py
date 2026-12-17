"""Regenerate the worked examples from the reference engine. Run from the repo root:
`uv run python tools/tiny_expected.py`.

- spec/examples/tiny/expected.json: the tiny city, seed 42, days 0-3, under the first rules.
- spec/changes/CR<k>-expected.json (k = 1..4): the same city, days 0-10, with change requests
  1..k applied.
- spec/changes/CR5-save-v1.json: the tiny city after day 12 as the first release saved it.
  CR5-save-v2.json: the format 2 file of that city once loaded. CR5-expected.json: the hash
  after loading and after each of days 13-20, and the state right after loading.

Layout: ledger entries and events one per line, the state indented.
"""

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "reference"))

from city import City  # noqa: E402

TINY = ROOT / "spec" / "examples" / "tiny"
CHANGES = ROOT / "spec" / "changes"
SEED = 42
DAYS = 3
CR_DAYS = 10  # days in CR<k>-expected.json
V1_DAY, V1_LAST_DAY = 12, 20  # CR5: the old save's day, and the last day checked after it
LATEST = 6


def one_line(item: dict[str, Any]) -> str:
    return json.dumps(item, ensure_ascii=True)


def tiny(stage: int) -> City:
    return City.from_files(TINY / "map.json", TINY / "citizens.json", SEED, stage=stage)


def render(stage: int = 1, days: int = DAYS) -> str:
    city = tiny(stage)
    hashes = {"0": city.state_hash()}
    for day in range(1, days + 1):
        city.step()
        hashes[str(day)] = city.state_hash()
    lines = ["{", f'  "seed": {SEED},', f'  "days": {days},', '  "hashes": {']
    lines.append(",\n".join(f'    "{d}": "{h}"' for d, h in hashes.items()))
    lines.append("  },")
    for key, items in (("ledger", city.ledger()), ("events", city.events())):
        lines.append(f'  "{key}": [')
        lines.append(",\n".join("    " + one_line(item) for item in items))
        lines.append("  ],")
    lines.append(f'  "state": {indented(city.state())}')
    lines.append("}")
    return "\n".join(lines) + "\n"


def indented(state: dict[str, Any]) -> str:
    return json.dumps(state, indent=2, ensure_ascii=True).replace("\n", "\n  ")


def write_cr5() -> None:
    """The old save, what loading it gives, and the format 2 file of the loaded city."""
    old = tiny(1)
    old.step(V1_DAY)
    v1 = CHANGES / "CR5-save-v1.json"
    v1.write_text(old.save_text(), encoding="utf-8")
    city = City.load(v1, stage=LATEST)
    (CHANGES / "CR5-save-v2.json").write_text(city.save_text(), encoding="utf-8")
    state = city.state()
    hashes = {str(V1_DAY): city.state_hash()}
    for day in range(V1_DAY + 1, V1_LAST_DAY + 1):
        city.step()
        hashes[str(day)] = city.state_hash()
    lines = ["{", f'  "seed": {SEED},', f'  "loaded_day": {V1_DAY},', '  "hashes": {']
    lines.append(",\n".join(f'    "{d}": "{h}"' for d, h in hashes.items()))
    lines.append("  },")
    lines.append(f'  "state": {indented(state)}')
    lines.append("}")
    (CHANGES / "CR5-expected.json").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    (TINY / "expected.json").write_text(render(), encoding="utf-8")
    for cr in range(1, 5):
        text = render(stage=cr + 1, days=CR_DAYS)
        (CHANGES / f"CR{cr}-expected.json").write_text(text, encoding="utf-8")
    write_cr5()


if __name__ == "__main__":
    main()
