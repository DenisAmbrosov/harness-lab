"""Command line: `python -m city run --map spec/maps/main --seed 1 --days 30`.

Prints one line per day: the day, the state hash, and how many key events happened that day.
"""

import argparse
from collections import Counter
from pathlib import Path

from .engine import City

COLUMNS = {
    "loans": "loan_issued",
    "closed": "road_closed",
    "bankrupt": "bankrupt",
    "evicted": "evicted",
    "departed": "departed",
    "arrived": "arrived",
}


def run(map_dir: Path, seed: int, days: int) -> None:
    city = City.from_files(map_dir / "map.json", map_dir / "citizens.json", seed)
    print("day  hash" + " " * 62 + "  ".join(COLUMNS))
    print(f"{0:>3}  {city.state_hash()}")
    seen = 0
    for _ in range(days):
        city.step()
        events = city.events()
        today = Counter(event["type"] for event in events[seen:])
        seen = len(events)
        counts = "  ".join(f"{today[kind]:>{len(name)}}" for name, kind in COLUMNS.items())
        print(f"{city.state()['day']:>3}  {city.state_hash()}  {counts}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="city")
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="run a city and print one line per day")
    run_parser.add_argument(
        "--map", required=True, type=Path, help="folder with map.json and citizens.json"
    )
    run_parser.add_argument("--seed", required=True, type=int)
    run_parser.add_argument("--days", required=True, type=int)
    args = parser.parse_args()
    run(args.map, args.seed, args.days)


if __name__ == "__main__":
    main()
