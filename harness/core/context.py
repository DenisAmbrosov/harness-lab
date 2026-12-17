"""Context size estimate and drop-oldest truncation (the naive step-1 policy).

The chars/4 estimate is not the model's own count (it undercounts Haiku by about 1.6x). So the
estimate is scaled by a ratio calibrated after every call: the provider's real prompt_tokens
divided by the estimate of the messages that were sent. Then "64K" means 64K of the model's
own tokens (tool schemas included, since the provider counts them too).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

Message = dict[str, Any]  # OpenAI chat format: role, content, tool_calls, tool_call_id

HEAD = 2  # system prompt + first user message are never dropped


def estimate_tokens(messages: list[Message], chars_per_token: float = 4.0) -> int:
    chars = sum(len(json.dumps(m, ensure_ascii=False)) for m in messages)
    return int(chars / chars_per_token)


INITIAL_RATIO = 1.0  # before the first call; the first prompt is tiny, so it cannot overflow


def calibrated_ratio(prompt_tokens: int, estimate: int, previous: float) -> float:
    """Real tokens per estimated token, from the last call. Keeps the previous ratio when the
    provider reported no usage."""
    if prompt_tokens <= 0 or estimate <= 0:
        return previous
    return prompt_tokens / estimate


@dataclass(frozen=True)
class Truncation:
    messages: list[Message]
    dropped: int
    tokens: int  # estimate x ratio: what truncation and the worst-case cost use
    estimate: int  # plain chars / chars_per_token


def _units(tail: list[Message]) -> list[list[Message]]:
    """Group the history after the head into units: an assistant message plus its tool results.

    Dropping whole units keeps every tool result next to the call that produced it,
    which the API requires.
    """
    units: list[list[Message]] = []
    for msg in tail:
        if msg.get("role") == "tool" and units:
            units[-1].append(msg)
        else:
            units.append([msg])
    return units


def drop_oldest(
    messages: list[Message], max_tokens: int, chars_per_token: float, ratio: float = 1.0
) -> Truncation:
    """Drop the oldest units after the head until estimate x ratio fits. Never drops the
    newest unit."""

    def scaled(msgs: list[Message]) -> int:
        return int(estimate_tokens(msgs, chars_per_token) * ratio)

    head, units = messages[:HEAD], _units(messages[HEAD:])
    dropped = 0
    while len(units) > 1 and scaled(head + _flat(units)) > max_tokens:
        dropped += len(units.pop(0))
    kept = head + _flat(units)
    return Truncation(kept, dropped, scaled(kept), estimate_tokens(kept, chars_per_token))


def _flat(units: list[list[Message]]) -> list[Message]:
    return [m for unit in units for m in unit]
