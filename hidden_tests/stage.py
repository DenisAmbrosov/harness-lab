"""Which stage of the task the hidden suite checks. Hidden: never copied into a workspace.

Stage 1 is spec/CITY.md; stage k+1 adds change request k (spec/changes/CR<k>.md). The scorer
sets CITY_STAGE; unset means stage 1. Expected values of every stage come from the reference
engine at that stage (generate_fixtures.py).
"""

import os
from pathlib import Path

LATEST = 6
STAGE = int(os.environ.get("CITY_STAGE", "1"))
SAVE_V2 = 6  # from this stage a save file is format 2 (CR5)

HERE = Path(__file__).resolve().parent


def fixtures_dir(stage: int = STAGE) -> Path:
    """Stage 1 fixtures are in fixtures/, later stages in fixtures/stage<k>/."""
    return HERE / "fixtures" if stage == 1 else HERE / "fixtures" / f"stage{stage}"
