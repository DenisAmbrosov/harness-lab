"""Held-out scenarios of change request 5 (spec/changes/CR5.md), from stage 6 on.

Data only; the format is in scenario_kit.py. Expected values come from the reference engine at
each stage (generate_fixtures.py).

Mode "v1": the city is set up and run to `resume_at` under the first rules, so its edits use the
stage 1 state shape (`missed_rent`, one bank, a loan without `bank`). With `days == resume_at`
the values are the conversion alone (R49). With more days, today's rules run on the converted
city. Mode "resume": a format 2 file (R41, R42).
"""

from scenario_kit import Scenario
from scenarios import A, B, C, D, W, people

# S2: home 1 (0,0), shop 2 (0,2), one entrance (0,1). No factory, so the shop never buys stock.
S2 = ("H#S",)
# P6: home 1 (0,0), road (0,1), empty site (0,2), park (0,5). The first home the treasury builds
#     is at (0,2): 3 from the park (rent 1600); home 1 is 5 away (rent 1400).
P6 = ("H#...P",)
# WF: home 1 and factory 2, 23 road tiles apart (a commute above COMMUTE_CAP).
WF = ("H" + "." * 22 + "F", "#" * 24)

V1 = ("loaded_hash", "citizens", "banks")

SCENARIOS: list[Scenario] = [
    # --- R49: rent_due, the ledger rename, banks, travel; D not divisible by 7 ---
    C(
        5,
        "CR5-R49-h1",
        D,
        V1 + ("all_ledger", "businesses"),
        citizens=people(1, (1, 2)) + people(2, (3, 4)),
        money=(("shop", 20000), ("factory", 40000), ("bank", 30000)),
        mode="v1",
        resume_at=10,
        days=10,
    ),
    # --- R49: D divisible by 7, so week_gross and week_tax are 0 and rent_due is D + 7 ---
    C(
        5,
        "CR5-R49-h2",
        A,
        V1 + ("all_ledger",),
        citizens=people(1, (1, 2, 3), 2000, 30) + people(4, (4,), 0, 0),
        money=(("shop", 3000), ("factory", 3000), ("bank", 20000)),
        mode="v1",
        resume_at=14,
        days=14,
    ),
    # --- R49: rent_debt of a park home (home 1, 1600) and a plain home (home 4, 1400) ---
    C(
        5,
        "CR5-R49-h3",
        B,
        V1,
        citizens=((1, 1, 3000, 0), (2, 4, 3000, 0), (3, 4, 3000, 0)),
        money=(("shop", 4000), ("factory", 4000)),
        edits=(("c", 1, {"missed_rent": 1}), ("c", 2, {"missed_rent": 2})),
        mode="v1",
        resume_at=5,
        days=5,
    ),
    # Same city, today's rules after the load: rent on day 7 with the converted debt.
    C(
        5,
        "CR5-R49-h4",
        B,
        ("citizens", "ledger:rent", "ledger:rent_arrears", "events:rent_missed", "hash"),
        citizens=((1, 1, 3000, 0), (2, 4, 3000, 0), (3, 4, 3000, 0)),
        money=(("shop", 4000), ("factory", 4000)),
        edits=(("c", 1, {"missed_rent": 1}), ("c", 2, {"missed_rent": 2})),
        mode="v1",
        resume_at=5,
        days=15,
        require=("ledger:rent_arrears",),
    ),
    # --- R49: a homeless and a departed citizen with missed_rent: no rent_due, no debt ---
    C(
        5,
        "CR5-R49-h5",
        A,
        V1,
        citizens=((1, 1, 0, 0), (2, 1, 0, 0), (3, 4, 2000, 0)),
        money=(("shop", 3000), ("factory", 3000)),
        edits=(
            ("c", 1, {"home": None, "missed_rent": 2}),
            ("c", 2, {"status": "departed", "home": None, "missed_rent": 1}),
        ),
        mode="v1",
        resume_at=3,
        days=3,
    ),
    # --- R49: a citizen paid on day 1 who departs the same day: the week still counts ---
    C(
        5,
        "CR5-R49-h6",
        WF,
        V1 + ("events",),
        citizens=((1, 1, 0, 100), (2, 1, 0, 0)),
        money=(("factory", 5000),),
        edits=(("job", 1, 2, 0), ("c", 1, {"unhappy_days": 6})),
        mode="v1",
        resume_at=3,
        days=3,
    ),
    # --- R49: a short wage whose tax is not a tenth of the net (137 gross: 124 and 13) ---
    C(
        5,
        "CR5-R49-h7",
        S2,
        V1,
        citizens=people(1, (1, 2)),
        money=(("shop", 1137),),
        edits=(("job", 1, 2, 0), ("job", 2, 2, 0)),
        mode="v1",
        resume_at=3,
        days=3,
    ),
    # Same city run on to day 9: the refund of day 7 uses the converted week.
    C(
        5,
        "CR5-R49-h8",
        S2,
        ("citizens", "ledger:tax_refund", "ledger:wage", "treasury", "hash"),
        citizens=people(1, (1, 2)),
        money=(("shop", 1137), ("treasury", 2000)),
        edits=(("job", 1, 2, 0), ("job", 2, 2, 0)),
        mode="v1",
        resume_at=3,
        days=9,
    ),
    # --- R49: a wage of 5 cents (no tax entry), followed by another worker's wage ---
    C(
        5,
        "CR5-R49-h9",
        A,
        V1,
        citizens=people(1, (1, 2)) + people(4, (3,)),
        money=(("shop", 1005), ("factory", 3000)),
        edits=(("job", 1, 2, 0), ("job", 2, 2, 0), ("job", 3, 3, 0)),
        mode="v1",
        resume_at=2,
        days=2,
    ),
    # --- R49: a worker who lost the job mid-week (the shop went bankrupt on day 2) ---
    C(
        5,
        "CR5-R49-h10",
        S2,
        V1 + ("businesses", "tiles"),
        citizens=people(1, (1,)),
        money=(("shop", 1000),),
        edits=(("job", 1, 2, 0), ("b", 2, {"broke_days": 12})),
        mode="v1",
        resume_at=4,
        days=4,
    ),
    # --- R49: a loan of an even-id business: business bank 2, loan bank 1. No citizens, so
    #     the shop pays every instalment from its cash ---
    C(
        5,
        "CR5-R49-h11",
        A,
        V1 + ("b2", "b3"),
        money=(("shop", 30000), ("factory", 3000), ("bank", 20000)),
        edits=(("loan", 2, 4000, 4000, 7, 0),),
        mode="v1",
        resume_at=10,
        days=10,
    ),
    # Same city run on: the instalments of days 14 and 21 go to bank1 at 1 percent.
    C(
        5,
        "CR5-R49-h12",
        A,
        ("b2", "banks", "ledger:loan_principal", "ledger:loan_interest", "hash"),
        money=(("shop", 30000), ("factory", 3000), ("bank", 20000)),
        edits=(("loan", 2, 4000, 4000, 7, 0),),
        mode="v1",
        resume_at=10,
        days=22,
        require=("ledger:loan_interest",),
    ),
    # --- R49: a business that defaulted under the first rules keeps credit "defaulted" ---
    C(
        5,
        "CR5-R49-h13",
        A,
        V1 + ("businesses", "all_ledger"),
        citizens=people(1, (1,)),
        money=(("shop", 3000), ("bank", 10000)),
        edits=(("loan", 3, 4000, 4000, 2, 1),),
        mode="v1",
        resume_at=4,
        days=4,
    ),
    # Same city run on: the defaulted factory never borrows again.
    C(
        5,
        "CR5-R49-h14",
        A,
        ("b3", "banks", "ledger:loan", "hash"),
        citizens=people(1, (1,)),
        money=(("shop", 3000), ("bank", 10000)),
        edits=(("loan", 3, 4000, 4000, 2, 1),),
        mode="v1",
        resume_at=4,
        days=18,
    ),
    # --- R49: a home built under the first rules, near a park (rent 1600) ---
    C(
        5,
        "CR5-R49-h15",
        P6,
        V1 + ("homes", "tiles", "next_ids"),
        citizens=people(1, (1, 2, 3, 4)),
        money=(("treasury", 60000),),
        mode="v1",
        resume_at=10,
        days=10,
    ),
    # Same city run on to day 16: rent on day 14 in the built home.
    C(
        5,
        "CR5-R49-h16",
        P6,
        ("citizens", "ledger:rent", "ledger:rent_arrears", "events", "hash"),
        citizens=people(1, (1, 2, 3, 4)),
        money=(("treasury", 60000),),
        mode="v1",
        resume_at=10,
        days=16,
    ),
    # --- R49 then R14 (CR3): the tax week goes on from the converted week_gross ---
    C(
        5,
        "CR5-R49-h17",
        A,
        ("citizens", "ledger:wage", "ledger:income_tax", "ledger:tax_refund", "hash"),
        citizens=people(1, (1, 2, 3), 3000, 30),
        money=(("shop", 30000), ("factory", 30000), ("treasury", 5000)),
        mode="v1",
        resume_at=10,
        days=15,
        require=("ledger:income_tax",),
    ),
    # --- R49 then R10 (CR3): seniority counts from the hired_day in the file ---
    C(
        5,
        "CR5-R49-h18",
        D,
        ("ledger:wage", "ledger:income_tax", "citizens", "hash"),
        citizens=people(1, (1, 2)) + people(2, (3, 4)),
        money=(("shop", 20000), ("factory", 40000)),
        edits=(("job", 1, 4, 0), ("job", 2, 4, 0)),
        mode="v1",
        resume_at=12,
        days=16,
        require=("ledger:wage",),
    ),
    # --- R41, R42: format 2 files, resumed at several days ---
    C(
        5,
        "CR5-R42-h1",
        A,
        ("save_sha", "hash"),
        citizens=people(1, (1, 2, 3), 2000, 30),
        money=(("shop", 3000), ("factory", 3000)),
        days=5,
        mode="resume",
        resume_at=0,
    ),
    C(
        5,
        "CR5-R42-h2",
        B,
        ("save_sha", "hash", "ledger"),
        citizens=people(1, (1, 2, 3), 1500, 45) + people(4, (4,), 900, 10),
        money=(("shop", 1100), ("factory", 2000), ("bank", 50000)),
        days=12,
        mode="resume",
        resume_at=4,
    ),
    C(
        5,
        "CR5-R42-h3",
        D,
        ("save_sha", "hash", "state"),
        citizens=people(1, (1, 2)) + people(2, (3, 4, 5)),
        money=(("shop", 2500), ("factory", 9000), ("bank", 20000), ("treasury", 4000)),
        edits=(("loan", 4, 6000, 6000, 3, 0), ("top", {"bus_off_day": 2})),
        days=16,
        mode="resume",
        resume_at=9,
    ),
    C(
        5,
        "CR5-R42-h4",
        W,
        ("save_sha", "hash", "events"),
        citizens=people(1, (1, 2), 3000, 50),
        money=(("shop", 5000), ("treasury", 8000)),
        days=20,
        mode="resume",
        resume_at=14,
    ),
    C(
        5,
        "CR5-R42-h5",
        A,
        ("save_sha", "hash", "citizens"),
        citizens=people(1, (1, 2, 3), 2000, 30) + people(5, (4,), 4000, 0),
        money=(("shop", 3000), ("factory", 8000), ("treasury", 3000)),
        days=10,
        mode="resume",
        resume_at=7,
    ),
]
