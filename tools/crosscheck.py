"""Run the reference engine and engine B side by side and report the first day they differ."""

import importlib.util
import sys
from pathlib import Path
from typing import Any

from city import City as RefCity

ROOT = Path(__file__).resolve().parent.parent


def load_engine_b() -> Any:
    path = ROOT / "crosscheck" / "engine_b" / "city.py"
    spec = importlib.util.spec_from_file_location("engine_b_city", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.City


def first_diff(a: Any, b: Any, path: str = "") -> str | None:
    if type(a) is not type(b):
        return f"{path}: type {type(a).__name__} vs {type(b).__name__}"
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                return f"{path}.{k}: missing in {'ref' if k not in a else 'B'}"
            d = first_diff(a[k], b[k], f"{path}.{k}")
            if d:
                return d
        return None
    if isinstance(a, list):
        for i, (x, y) in enumerate(zip(a, b, strict=False)):
            d = first_diff(x, y, f"{path}[{i}]")
            if d:
                return d
        if len(a) != len(b):
            return f"{path}: length {len(a)} vs {len(b)}"
        return None
    return None if a == b else f"{path}: ref={a!r} B={b!r}"


def main() -> int:
    map_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "spec/maps/main"
    seeds = [int(s) for s in sys.argv[2].split(",")] if len(sys.argv) > 2 else [1, 2, 3, 4, 5]
    days = int(sys.argv[3]) if len(sys.argv) > 3 else 120
    engine_b = load_engine_b()
    mapf, citf = map_dir / "map.json", map_dir / "citizens.json"
    bad = 0
    for seed in seeds:
        r, b = (
            RefCity.from_files(str(mapf), str(citf), seed),
            engine_b.from_files(str(mapf), str(citf), seed),
        )
        for day in range(days + 1):
            if day:
                r.step()
                b.step()
            if r.state_hash() != b.state_hash():
                parts = {
                    "state": (r.state(), b.state()),
                    "ledger": (r.ledger(), b.ledger()),
                    "events": (r.events(), b.events()),
                }
                where = next(
                    (f"{k}{d}" for k, (x, y) in parts.items() if (d := first_diff(x, y))),
                    "hash only",
                )
                print(f"seed {seed}: first divergence on day {day}: {where}")
                bad += 1
                break
        else:
            print(f"seed {seed}: identical for {days} days")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
