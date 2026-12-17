"""Hard caps on spend, turns and wall-clock time, checked before every model call."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from harness.core.config import Caps


@dataclass
class Budget:
    caps: Caps
    clock: Callable[[], float] = time.monotonic
    started: float = field(init=False)
    spent_usd: float = 0.0
    turns: int = 0
    turn_limit: int | None = None  # set inside turn_cap(): stop when turns reach it
    turn_limit_reason: str = ""

    def __post_init__(self) -> None:
        self.started = self.clock()

    def elapsed_minutes(self) -> float:
        return (self.clock() - self.started) / 60

    def record_call(self, cost_usd: float) -> None:
        self.turns += 1
        self.spent_usd += cost_usd

    @contextmanager
    def turn_cap(self, turns: int, reason: str) -> Iterator[None]:
        """Inside the block, also stop after `turns` more calls (a sub-agent's own cap)."""
        self.turn_limit, self.turn_limit_reason = self.turns + turns, reason
        try:
            yield
        finally:
            self.turn_limit = None

    def stop_reason(self, next_call_worst_usd: float = 0.0) -> str | None:
        """Why the run must stop before the next call, or None to go on."""
        if self.spent_usd + next_call_worst_usd > self.caps.max_spend_usd:
            return "cap_spend"
        if self.turns >= self.caps.max_turns:
            return "cap_turns"
        if self.elapsed_minutes() >= self.caps.max_wall_minutes:
            return "cap_wall_clock"
        if self.turn_limit is not None and self.turns >= self.turn_limit:
            return self.turn_limit_reason
        return None
