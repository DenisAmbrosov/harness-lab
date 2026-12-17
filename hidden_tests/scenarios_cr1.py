"""Held-out scenarios of change request 1 (spec/changes/CR1.md), from stage 2 on.

Data only; the format is in scenario_kit.py. Expected values come from the reference engine at
each stage (generate_fixtures.py). Situations differ from visible_tests/cr1/. Rents: 1400, or
1600 for a home with a park within 3 tiles (map B: home 1 yes, home 4 no).
"""

from scenario_kit import Scenario
from scenarios import A, B, C, D, N, W, draw, people

PARK_N = ("PH#",)  # park (0,0), home 1 (0,1): rent 1600
# Bigger map: homes 1, 3, 5, 8 (home 1 near the park), shops 2, 6, factories 4, 7.
BIG = ("PH.S.H.F", "########", "H.S.F.H.", "########")


def calm(days: int, ids: tuple[int, ...]) -> int:
    """The lowest seed with no fire draw (R29) on days 1..days for these business ids."""
    seed = 0
    while any(draw(seed, d, "fire", i) % 120 == 0 for d in range(1, days + 1) for i in ids):
        seed += 1
    return seed


def debt(cid: int, amount: int, due: int | None = 1, **more: object) -> tuple:
    """An edit giving citizen `cid` a rent debt and a rent day."""
    return ("c", cid, {"rent_debt": amount, "rent_due": due, **more})


def homeless(cid: int, amount: int, **more: object) -> tuple:
    return ("c", cid, {"home": None, "rent_due": None, "rent_debt": amount, **more})


SCENARIOS: list[Scenario] = [
    # --- R1.3 start values ---
    C(
        1,
        "CR1-R1-h1",
        D,
        ("c1", "c2", "c4"),
        citizens=((1, 5, 700, 0), (2, 2, 0, 10), (4, 1, 30, 90)),
        days=0,
    ),
    C(1, "CR1-R1-h2", B, ("citizens",), citizens=people(1, (1, 2)) + ((3, 4, 50, 20),), days=0),
    C(1, "CR1-R1-h3", N, ("citizens",), citizens=((1, 1, 0, 60), (2, 1, 8000, 60)), days=6),
    # --- R11 rent ---
    C(
        1,
        "CR1-R11-h1",  # park and no park; cash at, below and just above rent + reserve
        B,
        ("ledger:rent", "ledger:rent_arrears", "events:rent_missed", "citizens"),
        citizens=(
            (1, 1, 2600, 50),
            (2, 1, 2599, 50),
            (3, 4, 2400, 50),
            (4, 4, 1000, 50),
            (5, 4, 1001, 50),
        ),  # fmt: skip
        seed=calm(7, (2, 3, 5)),
        days=7,
        require=("events:rent_missed",),
    ),
    C(
        1,
        "CR1-R11-h2",  # cash covers only old debt: arrears only, no rent entry
        N,
        ("ledger", "events:rent_missed", "c1", "c2"),
        citizens=((1, 1, 1800, 60), (2, 1, 1500, 60)),
        edits=(debt(1, 2000, 3), debt(2, 500, 3)),
        days=3,
        require=("ledger:rent_arrears",),
    ),
    C(
        1,
        "CR1-R11-h3",  # three tenants with three rent days after day 20
        N,
        ("ledger:rent", "citizens"),
        citizens=people(1, (1, 2, 3), 9000, 60),
        edits=(("day", 20), debt(1, 0, 21), debt(2, 0, 23), debt(3, 0, 27)),
        days=8,
        require=("ledger:rent",),
    ),
    C(
        1,
        "CR1-R11-h4",  # an arrival on day 1 pays on day 8 and 15, the others on 7 and 14
        ("H#H",),
        ("ledger:rent", "c3.rent_due", "events:arrived"),
        citizens=((1, 1, 6000, 0), (2, 2, 6000, 0)),
        days=15,
        require=("events:arrived",),
    ),
    # --- R22 missed rent and eviction ---
    C(
        1,
        "CR1-R22-h1",  # no cash: 1470, 3013, then 4633 above 4500 on day 21
        N,
        ("events", "c1"),
        citizens=((1, 1, 0, 40),),
        days=21,
        require=("events:evicted",),
    ),
    C(
        1,
        "CR1-R22-h2",  # park rent: debt after the fee 4500 stays, 4501 is evicted
        PARK_N,
        ("events", "citizens", "ledger"),
        citizens=((1, 1, 500, 40), (2, 1, 500, 40)),
        edits=(debt(1, 2686), debt(2, 2687)),
        require=("events:evicted",),
    ),
    C(
        1,
        "CR1-R22-h3",  # an evicted worker loses job and rent day, keeps the debt
        A,
        ("c1", "events", "ledger:rent_arrears", "ledger:wage"),
        citizens=((1, 1, 0, 0),),
        money=(("shop", 5000),),
        edits=(("job", 1, 2, 0), debt(1, 3500)),
        seed=calm(3, (2, 3)),
        days=3,
        require=("events:evicted",),
    ),
    C(
        1,
        "CR1-R22-h4",  # fee floor on small debts: 20, 39, 40 before the fee
        N,
        ("events:rent_missed", "ledger:rent", "treasury"),
        citizens=((1, 1, 2380, 40), (2, 1, 2361, 40), (3, 1, 2360, 40)),
        days=7,
        require=("events:rent_missed",),
    ),
    C(
        1,
        "CR1-R22-h5",  # park home, benefits as income: debt 210 on day 7, 1060 on day 14
        PARK_N,
        ("events:rent_missed", "ledger:rent_arrears", "ledger:rent", "c1"),
        citizens=((1, 1, 0, 40),),
        money=(("treasury", 2400),),
        days=14,
        require=("ledger:rent_arrears",),
    ),
    # --- R43 debt collection ---
    C(
        1,
        "CR1-R43-h1",  # evicted from a park home with exactly the reserve: collected same day
        B,
        ("citizens", "ledger", "events:evicted"),
        citizens=((1, 1, 1000, 40), (2, 1, 1000, 40)),
        edits=(debt(1, 2686), debt(2, 2687)),
        seed=calm(1, (2, 3, 5)),
        require=("events:evicted",),
    ),
    C(
        1,
        "CR1-R43-h2",  # homeless with more cash than debt: no reserve, nothing on later days
        N,
        ("ledger:rent_arrears", "c1"),
        citizens=((1, 1, 5000, 0),),
        edits=(homeless(1, 3000),),
        days=5,
        require=("ledger:rent_arrears",),
    ),
    C(
        1,
        "CR1-R43-h3",  # order: first pass (rent of c2), then the second pass by id
        N,
        ("ledger", "events", "citizens"),
        citizens=((1, 1, 500, 40), (2, 1, 800, 40), (3, 1, 50, 40), (4, 1, 0, 40)),
        edits=(homeless(1, 200), debt(2, 4000), homeless(3, 100), homeless(4, 0)),
        require=("events:evicted",),
    ),
    C(
        1,
        "CR1-R43-h4",  # evicted on day 7 after wages: later days collect nothing more
        A,
        ("ledger:rent_arrears", "c1", "c2"),
        citizens=((1, 1, 0, 0), (2, 4, 0, 0)),
        money=(("shop", 20000),),
        edits=(("job", 1, 2, 0), debt(1, 9000, 7)),
        seed=calm(10, (2, 3)),
        days=10,
        require=("events:evicted",),
    ),
    # --- R37 departures with debt ---
    C(
        1,
        "CR1-R37-h1",  # housed, cash equal to the debt: all paid, nothing written off
        W,
        ("c1", "events", "ledger"),
        citizens=((1, 1, 2000, 100),),
        edits=(("job", 1, 2, 0), ("c", 1, {"rent_debt": 2000, "unhappy_days": 6})),
        seed=calm(1, (2,)),
        require=("events:departed",),
    ),
    C(
        1,
        "CR1-R37-h2",  # rent day and departure on the same day: rent first, then the debt
        W,
        ("c1", "events", "ledger"),
        citizens=((1, 1, 1500, 100),),
        edits=(("job", 1, 2, 0), debt(1, 0, 1, unhappy_days=6)),
        seed=calm(1, (2,)),
        require=("events:departed", "events:rent_missed"),
    ),
    C(
        1,
        "CR1-R37-h3",  # evicted, collected and departed on one day
        N,
        ("c1", "events", "ledger"),
        citizens=((1, 1, 1200, 100),),
        edits=(debt(1, 4000, 1, unhappy_days=6),),
        require=("events:debt_written_off",),
    ),
    C(
        1,
        "CR1-R37-h4",  # homeless leavers: one cleared by R43 first, one with debt left
        N,
        ("citizens", "events", "ledger"),
        citizens=((1, 1, 5000, 100), (2, 1, 700, 100), (3, 1, 900, 100)),
        edits=(
            homeless(1, 1000, unhappy_days=6),
            homeless(2, 1000, unhappy_days=6),
            homeless(3, 0, unhappy_days=6),
        ),  # fmt: skip
        require=("events:debt_written_off",),
    ),
    # --- R38 arrivals ---
    C(
        1,
        "CR1-R38-h1",  # arrival on day 5: rent due on day 12
        N,
        ("c2", "events:arrived"),
        citizens=((1, 1, 0, 0),),
        edits=(("day", 4),),
        require=("events:arrived",),
    ),
    C(
        1,
        "CR1-R38-h2",  # arrival in a park home pays 1600 on day 8
        PARK_N,
        ("c2", "ledger:rent"),
        citizens=((1, 1, 900, 0),),
        days=8,
        require=("events:arrived",),
    ),
    C(
        1,
        "CR1-R38-h3",  # arrival on a day others pay: not charged until a week later
        N,
        ("c2.rent_due", "ledger:rent"),
        citizens=((1, 1, 5000, 0),),
        edits=(("day", 6),),
        days=2,
        require=("events:arrived",),
    ),
    # --- I10 rent books ---
    C(
        1,
        "CR1-I10-h1",  # eviction, departure and part payments: the books at the end
        N,
        ("citizens", "twice_same"),
        citizens=((1, 1, 1000, 40), (2, 1, 0, 40), (3, 1, 2500, 40)),
        edits=(("c", 2, {"rent_debt": 3500}),),
        days=16,
        mode="twice",
        require=("events:debt_written_off",),
    ),
    # --- R41, R42 resume across a rent day ---
    C(
        1,
        "CR1-R42-h1",  # saved the day before a rent day with debt, park home
        PARK_N,
        ("hash", "save_is_hash", "c1"),
        citizens=((1, 1, 2100, 40), (2, 1, 300, 40)),
        days=15,
        mode="resume",
        resume_at=13,
    ),
    C(
        1,
        "CR1-R42-h2",  # saved on a rent day, own rent days, a homeless debtor
        N,
        ("hash", "ledger:rent_arrears", "citizens"),
        citizens=((1, 1, 3000, 40), (2, 1, 1700, 40), (3, 1, 400, 40)),
        edits=(debt(2, 600, 4), homeless(3, 900)),
        days=12,
        mode="resume",
        resume_at=4,
    ),
    # --- composed ---
    C(
        1,
        "CR1-mix-h1",
        D,
        ("hash", "ledger:rent_arrears", "events:rent_missed", "citizens"),
        citizens=people(1, (1, 2), 2500, 30) + people(2, (3, 4), 1200, 50) + ((5, 5, 0, 20),),
        money=(("shop", 4000), ("factory", 6000), ("treasury", 3000)),
        edits=(debt(3, 900, 3), debt(5, 2500, 5)),
        seed=calm(30, (3, 4)),
        days=30,
        require=("events:rent_missed",),
    ),
    C(
        1,
        "CR1-mix-h2",
        B,
        ("hash", "events:evicted", "ledger:rent", "c1", "c4"),
        citizens=people(1, (1, 2, 3), 1800, 40) + people(4, (4, 5), 900, 60),
        money=(("shop", 2000), ("factory", 2500)),
        edits=(debt(4, 3200, 2),),
        seed=calm(25, (2, 3, 5)),
        days=25,
        require=("events:evicted",),
    ),
    C(
        1,
        "CR1-mix-h3",
        BIG,
        ("hash", "events:rent_missed", "events:evicted", "ledger:rent_arrears", "treasury"),
        citizens=people(1, (1, 2, 3), 4000, 20)
        + people(3, (4, 5), 1500, 50)
        + people(5, (6, 7, 8), 0, 30)
        + people(8, (9, 10), 2500, 0),
        money=(("shop", 5000), ("factory", 8000), ("bank", 30000)),
        edits=(debt(6, 2000, 6), debt(7, 4200, 3), debt(9, 300, 2)),
        seed=calm(40, (2, 4, 6, 7)),
        days=40,
        require=("events:evicted", "ledger:rent_arrears"),
    ),
    C(
        1,
        "CR1-mix-h4",
        D,
        ("hash", "events:departed", "events:debt_written_off", "c5"),
        citizens=people(1, (1, 2), 0, 60) + people(5, (5,), 1300, 80),
        money=(("factory", 1500),),
        edits=(debt(1, 3000, 2), debt(5, 1500, 4)),
        seed=calm(20, (3, 4)),
        days=20,
        mode="resume",
        resume_at=9,
        require=("events:debt_written_off",),
    ),
]
