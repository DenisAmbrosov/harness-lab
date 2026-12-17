"""Stages of the task. Stage 1 is spec/CITY.md; stage k+1 adds change request k (spec/changes/).

The stage is a property of the reference engine only, so that it can stand in for the correct
engine at every stage. An engine built by an agent has one behaviour, the current one. The
default stage comes from the environment variable CITY_STAGE (1 if unset); the tests of this
repo set it, or pass `stage=` to `City.from_files` and `City.load`.
"""

import os

BASE = 1
RENT_DEBT = 2  # CR1
TWO_BANKS = 3  # CR2
PAY_TAX = 4  # CR3
BUSES = 5  # CR4
SAVE_V2 = 6  # CR5
LATEST = SAVE_V2


def default_stage() -> int:
    stage = int(os.environ.get("CITY_STAGE", str(BASE)))
    if not BASE <= stage <= LATEST:
        raise ValueError(f"CITY_STAGE must be {BASE}..{LATEST}, got {stage}")
    return stage
