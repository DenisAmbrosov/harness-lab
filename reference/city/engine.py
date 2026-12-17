"""Section 10: the engine contract, `City`."""

import hashlib
import json
import os
from typing import Any

from . import saves
from .day import run_day
from .loading import read_json, state_of, world_from_files, world_from_saved
from .model import World
from .stages import SAVE_V2, default_stage

PathLike = str | os.PathLike[str]


class City:
    """A city that runs day by day. Hidden tests use only these methods.

    `stage` (stages.py) exists only in this reference engine: it picks which change requests
    apply. Left out, it is the default stage.
    """

    def __init__(self, world: World) -> None:
        self._world = world

    @classmethod
    def from_files(
        cls, map_path: PathLike, citizens_path: PathLike, seed: int, stage: int | None = None
    ) -> "City":
        """R1: load the map and citizens files; the city is at day 0."""
        stage = default_stage() if stage is None else stage
        return cls(world_from_files(map_path, citizens_path, seed, stage))

    def step(self, days: int = 1) -> None:
        """Run `days` whole days (section 5)."""
        if days < 0:
            raise ValueError("days must be 0 or more")
        for _ in range(days):
            run_day(self._world)

    def state(self) -> dict[str, Any]:
        """R13: a new dict each call."""
        return state_of(self._world)

    def ledger(self) -> list[dict[str, Any]]:
        """R2: a new list of new dicts, oldest first."""
        return [dict(entry) for entry in self._world.ledger.entries]

    def events(self) -> list[dict[str, Any]]:
        """R12: a new list of new dicts, oldest first."""
        return [dict(event) for event in self._world.events.entries]

    def canonical_text(self) -> str:
        """Section 10: the canonical text the hash is made of."""
        return json.dumps(
            {"events": self.events(), "ledger": self.ledger(), "state": self.state()},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        )

    def state_hash(self) -> str:
        """R42: SHA-256 of the canonical text."""
        return hashlib.sha256(self.canonical_text().encode("utf-8")).hexdigest()

    def save_text(self) -> str:
        """R41: the canonical text; from CR5 the format 2 text."""
        if self._world.stage < SAVE_V2:
            return self.canonical_text()
        return saves.text_v2(self.state_hash(), self.state(), self.ledger(), self.events())

    def save(self, path: PathLike) -> None:
        """R41: write the save file."""
        with open(path, "wb") as handle:
            handle.write(self.save_text().encode("utf-8"))

    @classmethod
    def load(cls, path: PathLike, stage: int | None = None) -> "City":
        """R41: read a save file, also one written by another engine. From CR5: a format 2
        file whose hash is checked, or a format 1 file of the first release, converted."""
        stage = default_stage() if stage is None else stage
        saved = read_json(path)
        if stage < SAVE_V2:
            return cls(world_from_saved(saved, stage))
        current, stated_hash = saves.read(saved)
        city = cls(world_from_saved(current, stage))
        if stated_hash is not None and stated_hash != city.state_hash():
            raise ValueError("the save file's hash does not match its content")
        return city
