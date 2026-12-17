"""G7: the only source of chance, a hash of (seed, day, kind, id). No random number generator."""

import hashlib


def draw(seed: int, day: int, kind: str, entity_id: int) -> int:
    text = f"{seed}:{day}:{kind}:{entity_id}"
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest(), 16)
