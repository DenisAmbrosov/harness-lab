"""Held-out scenarios of change request 4 (spec/changes/CR4.md), from stage 5 on.

Data only; the format is in scenario_kit.py. Expected values come from the reference engine at
each stage (generate_fixtures.py).

Most maps are one road on row 1 under a row of buildings: a building at column k has its
entrance at (1, k), so a path from column h to column k has length L = k - h.
"""

from scenario_kit import Scenario
from scenarios import C, W, draw, people


def line(length: int, end: str = "F") -> tuple[str, ...]:
    """Home 1 at (0,0), business 2 at (0,length): L = length."""
    return ("H" + "." * (length - 1) + end, "#" * (length + 1))


def calm(days: int, ids: tuple[int, ...]) -> int:
    """Lowest seed with no fire draw on days 1..days for these business ids."""
    seed = 0
    while any(draw(seed, d, "fire", i) % 120 == 0 for d in range(1, days + 1) for i in ids):
        seed += 1
    return seed


# Homes 1 (col 0), 2 (col 1), 3 (col 2), factory 4 (col 6): L = 6, 5, 4.
STEPS = ("HHH...F", "#######")
# Homes 1 (col 0), 2 (col 2), 3 (col 5), 4 (col 6), factory 5 (col 13): L = 13, 11, 8, 7.
SPREAD = ("H.H..HH......F", "#" * 14)
# Homes 1 (col 0), 2 (col 1), factory 3 (col 13): L = 13 and 12.
EDGE = ("HH...........F", "#" * 14)
# Homes 1 (col 0), 2 (col 4), shop 3 (col 7): L = 7 and 3.
MEAL = ("H...H..S", "#" * 8)
# Homes 1 (col 0), 2 (col 1), factory 3 (col 19): L = 19 (bus 9, late) and 18 (bus 8).
LATE_BUS = ("HH" + "." * 17 + "F", "#" * 20)
# Home 1 (col 0), factory 2 (col 8), home 3 (col 14): L 8 from home 1, 6 from home 3.
TWO_SIDES = ("H.......F.....H", "#" * 15)
# A city on one long road: homes at cols 0, 3, 9, shop 4 at col 12, factory 5 at col 20.
TOWN = ("H..H.....H..S.......F", "#" * 21)
# Home 1 (0,0) on the road, factory 2 at (0,6), home 3 (3,0) without a road (jobless).
# Homes 1 (col 0), 2 (col 5), shop 3 (col 10), factory 4 (col 20), home 5 (col 24).
LONG = ("H....H....S.........F...H", "#" * 25)
# Homes 1 (col 0), 2 (col 2), shop 3 (col 8), home 4 (col 15), factory 5 (col 27).
FAR = ("H.H.....S......H...........F", "#" * 28)
ISLAND = ("H.....F", "#######", ".......", "H......")

SCENARIOS: list[Scenario] = [
    # --- R6 going to work, replaced ---
    C(
        4,
        "CR4-R6-h1",
        STEPS,
        ("c1.travel", "c1.commute", "c1.cash", "c2.travel", "c2.commute", "ledger:bus_fare"),
        # The factory has no cash: no wages. c1 (L 5) rides with 300, then 150, then walks with 0.
        citizens=((1, 2, 300, 0), (2, 3, 5000, 0)),
        edits=(("job", 1, 4, 0), ("job", 2, 4, 0)),
        money=(("treasury", 9000),),
        seed=calm(3, (4,)),
        days=3,
        require=("ledger:bus_fare",),
    ),
    C(
        4,
        "CR4-R6-h2",
        SPREAD,
        ("c1.commute", "c2.commute", "c3.commute", "c4.commute", "c1.travel", "ledger:bus_fare"),
        # Bus commutes 2 + ceil(L / 3): L 13 -> 7, 11 -> 6, 8 -> 5, 7 -> 5.
        citizens=((1, 1, 1000, 0), (2, 2, 1000, 0), (3, 3, 1000, 0), (4, 4, 1000, 0)),
        edits=tuple(("job", i, 5, 0) for i in (1, 2, 3, 4)),
        money=(("treasury", 9000), ("factory", 9000)),
        seed=calm(1, (5,)),
        require=("ledger:bus_fare",),
    ),
    C(
        4,
        "CR4-R6-h3",
        EDGE,
        ("c1", "c2", "c3", "ledger:wage", "roads"),
        # bus_off_day 1: c1 (L 13, 0 cents) and c3 (L 13, rich) stay home, c2 (L 12) walks.
        citizens=((1, 1, 0, 0), (2, 2, 0, 0), (3, 1, 3000, 0)),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0), ("job", 3, 3, 0), ("top", {"bus_off_day": 1})),
        money=(("factory", 9000),),
        seed=calm(1, (3,)),
        require=("ledger:wage",),
    ),
    C(
        4,
        "CR4-R6-h4",
        line(7),
        ("c1.travel", "c1.commute", "ledger:bus_fare", "ledger:wage"),
        # The employer burns on days 1-3: no fare, no trip. Day 4: a ride.
        citizens=((1, 1, 1000, 0),),
        edits=(("job", 1, 2, 0), ("b", 2, {"fire_until": 3})),
        money=(("treasury", 9000), ("factory", 9000)),
        seed=calm(4, (2,)),
        days=4,
        require=("ledger:bus_fare",),
    ),
    C(
        4,
        "CR4-R6-h5",
        MEAL,
        ("c1.hunger", "c2.hunger", "c1.cash", "ledger:food", "ledger:bus_fare"),
        # Stock 10 raises the price to 945. c1 rides (1050 - 150 = 900 < 945): no meal.
        # c2 walks 3 and buys.
        citizens=((1, 1, 1050, 40), (2, 2, 1050, 40)),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0), ("stock", 3, 10)),
        money=(("treasury", 9000), ("shop", 9000)),
        seed=calm(1, (3,)),
        require=("ledger:food", "ledger:bus_fare"),
    ),
    C(
        4,
        "CR4-R6-h6",
        TWO_SIDES,
        ("roads", "c1.travel", "c2.travel", "c3.travel"),
        # Two riders from the west close (1,3) on day 1 (repaired in step 18); c3 from the east
        # walks on day 1 (no fare money) and rides on day 2: one trip per day either way.
        citizens=((1, 1, 500, 0), (2, 1, 500, 0), (3, 3, 0, 0)),
        edits=(("job", 1, 2, 0), ("job", 2, 2, 0), ("job", 3, 2, 0)),
        money=(("treasury", 9000), ("factory", 9000)),
        road_condition=((1, 3, 2), (1, 12, 3)),
        seed=calm(2, (2,)),
        days=2,
        require=("ledger:bus_fare",),
    ),
    # --- R47 late workers ---
    C(
        4,
        "CR4-R47-h1",
        LATE_BUS,
        ("c1.commute", "c2.commute", "ledger:wage", "ledger:income_tax"),
        # By bus: L 19 -> 9 (late, 800), L 18 -> 8 (on time, 1000).
        citizens=((1, 1, 1000, 0), (2, 2, 1000, 0)),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0)),
        money=(("treasury", 9000), ("factory", 9000)),
        seed=calm(1, (3,)),
        require=("ledger:bus_fare",),
    ),
    C(
        4,
        "CR4-R47-h2",
        line(11),
        ("ledger:wage", "ledger:income_tax", "c1.week_gross", "c1.week_tax"),
        # Day 20, hired day 0: full 1100, cut 880. Week so far 4500 / 450:
        # tax T(5380) - T(4500) = 576 - 450 = 126.
        citizens=((1, 1, 0, 0),),
        edits=(
            ("day", 19),
            ("job", 1, 2, 0),
            ("c", 1, {"rent_due": 21, "week_gross": 4500, "week_tax": 450}),
        ),
        money=(("factory", 9000),),
        seed=calm(20, (2,)),
        require=("ledger:wage",),
    ),
    C(
        4,
        "CR4-R47-h3",
        ("HH........F", "#" * 11),
        ("ledger:wage", "events:wages_short"),
        # No fare money: c1 walks 10, c2 walks 9, both late and owed 800. Factory 1500, paid
        # by hired day: c1 800, c2 700, wages_short 100.
        citizens=((1, 1, 0, 0), (2, 2, 0, 0)),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 1)),
        money=(("factory", 1500),),
        seed=calm(1, (3,)),
        require=("events:wages_short",),
    ),
    C(
        4,
        "CR4-R47-h4",
        line(10),
        ("ledger:loan", "events:loan_issued", "ledger:wage", "banks"),
        # Two late workers: cut wages 1600, full 2000. Cash 1800 < 2000: R31.3 holds, loan.
        citizens=((1, 1, 0, 0), (2, 1, 0, 0)),
        edits=(("job", 1, 2, 0), ("job", 2, 2, 0), ("b", 2, {"revenue": [0, 0, 0, 0, 0, 0, 2000]})),
        money=(("factory", 1800), ("bank", 100000)),
        seed=calm(1, (2,)),
        require=("ledger:loan",),
    ),
    C(
        4,
        "CR4-R47-h5",
        line(30),
        ("c1.week_gross", "c1.week_tax", "c1.commute", "ledger:income_tax"),
        # Bus every day, commute 12, late: 800 gross a day for 6 days.
        citizens=((1, 1, 3000, 0),),
        edits=(("job", 1, 2, 0),),
        money=(("treasury", 20000), ("factory", 20000)),
        seed=calm(6, (2,)),
        days=6,
        require=("ledger:bus_cost",),
    ),
    # --- R48 running the buses ---
    C(
        4,
        "CR4-R48-h1",
        SPREAD,
        ("ledger:bus_cost", "treasury", "bus_off_day"),
        # Four riders, one bus cost a day.
        citizens=((1, 1, 1000, 0), (2, 2, 1000, 0), (3, 3, 1000, 0), (4, 4, 1000, 0)),
        edits=tuple(("job", i, 5, 0) for i in (1, 2, 3, 4)),
        money=(("treasury", 2000), ("factory", 9000)),
        seed=calm(2, (5,)),
        days=2,
        require=("ledger:bus_cost",),
    ),
    C(
        4,
        "CR4-R48-h2",
        line(6),
        ("events:bus_suspended", "bus_off_day", "treasury", "ledger:bus_cost"),
        # No wages (factory 0): treasury 1049 + fare 150 = 1199, short by 1.
        citizens=((1, 1, 1000, 0),),
        edits=(("job", 1, 2, 0),),
        money=(("treasury", 1049),),
        seed=calm(1, (2,)),
        require=("events:bus_suspended",),
    ),
    C(
        4,
        "CR4-R48-h3",
        line(6),
        ("events:bus_suspended", "bus_off_day", "treasury", "ledger:bus_cost"),
        # Treasury 1050 + 150 = 1200 exactly: paid, 0 left.
        citizens=((1, 1, 1000, 0),),
        edits=(("job", 1, 2, 0),),
        money=(("treasury", 1050),),
        seed=calm(1, (2,)),
        require=("ledger:bus_cost",),
    ),
    C(
        4,
        "CR4-R48-h4",
        EDGE,
        ("ledger:bus_fare", "events:bus_suspended", "bus_off_day", "c1", "c2"),
        # Day 1: two ride, treasury 300: suspended. Day 2: c1 (L 13) stays home, c2 (L 12)
        # walks, no cost. Day 3: both ride again, suspended again.
        citizens=((1, 1, 1000, 0), (2, 2, 1000, 0)),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0)),
        seed=calm(3, (3,)),
        days=3,
        require=("events:bus_suspended",),
    ),
    C(
        4,
        "CR4-R48-h5",
        STEPS,
        ("events:bus_suspended", "ledger:bus_cost", "bus_off_day", "c3.travel", "c1.travel"),
        # Treasury 0, nobody rides: c1 (L 6) has no fare money, c3 (L 4) walks, c2 has no job.
        citizens=((1, 1, 100, 0), (2, 2, 5000, 0), (3, 3, 5000, 0)),
        edits=(("job", 1, 4, 0), ("job", 3, 4, 0), ("c", 2, {"home": None, "rent_due": None})),
        money=(("factory", 9000),),
        seed=calm(1, (4,)),
    ),
    # --- R40 the order of the treasury's spending ---
    C(
        4,
        "CR4-R40-h1",
        ISLAND,
        ("ledger", "events:bus_suspended", "bus_off_day", "treasury"),
        # Day 7: the benefit (800) leaves too little for the bus cost; day 6 had enough.
        citizens=((1, 1, 3000, 0), (2, 3, 0, 0)),
        edits=(
            ("day", 5),
            ("job", 1, 2, 1),
            ("c", 2, {"rent_due": 14}),
            ("c", 1, {"rent_due": 14}),
        ),
        money=(("treasury", 2500), ("factory", 9000)),
        seed=calm(7, (2,)),
        days=2,
        require=("events:bus_suspended", "ledger:bus_cost"),
    ),
    C(
        4,
        "CR4-R40-h2",
        ISLAND,
        ("ledger", "treasury", "bus_off_day"),
        # Day 7, enough for everything: benefit, refund (week 1200 gross), then the bus cost.
        citizens=((1, 1, 3000, 0), (2, 3, 0, 0)),
        edits=(
            ("day", 6),
            ("job", 1, 2, 1),
            ("c", 1, {"week_gross": 200, "week_tax": 20, "rent_due": 14}),
            ("c", 2, {"rent_due": 14}),
        ),
        money=(("treasury", 9000), ("factory", 9000)),
        seed=calm(7, (2,)),
        require=("ledger:tax_refund", "ledger:bus_cost"),
    ),
    C(
        4,
        "CR4-R40-h3",
        line(8),
        ("ledger:road_repair", "ledger:bus_cost", "roads", "treasury"),
        # The bus cost (step 13b) comes before the repair (step 18): 5900 + 150 + 100 - 1200
        # leaves 4950 < 5000, so the worn tile is not repaired.
        citizens=((1, 1, 1000, 0),),
        edits=(("job", 1, 2, 0),),
        money=(("treasury", 5900), ("factory", 9000)),
        road_condition=((1, 4, 100),),
        seed=calm(1, (2,)),
        require=("ledger:bus_cost",),
    ),
    # --- R24 happiness with a bus commute ---
    C(
        4,
        "CR4-R24-h1",
        ("PH" + "." * 39 + "F", "#" * 42),
        ("c1.happiness", "c1.commute", "c2.happiness", "c2.commute"),
        # Park next to home 1. c1 by bus (L 40 -> 2 + 14 = 16), c2 too poor: 40 > 12, home.
        citizens=((1, 1, 1000, 30), (2, 1, 0, 30)),
        edits=(("job", 1, 2, 0), ("job", 2, 2, 0)),
        money=(("treasury", 9000), ("factory", 9000)),
        seed=calm(1, (2,)),
        require=("ledger:bus_fare",),
    ),
    C(
        4,
        "CR4-R24-h2",
        line(64),
        ("c1.happiness", "c1.commute", "ledger:wage"),
        # L 64 by bus: commute 2 + 22 = 24, capped at 20 in R24; late.
        citizens=((1, 1, 1000, 0),),
        edits=(("job", 1, 2, 0),),
        money=(("treasury", 9000), ("factory", 9000)),
        seed=calm(1, (2,)),
        require=("ledger:bus_fare",),
    ),
    # --- travel kept by an evicted citizen (CR1 R22) and on bankruptcy (R36) ---
    C(
        4,
        "CR4-R22-h1",
        line(9),
        ("c1", "events:evicted"),
        # c1 walks 9 (no fare money), late; then evicted on rent day 1: travel stays "walk".
        citizens=((1, 1, 100, 0),),
        edits=(("job", 1, 2, 0), ("c", 1, {"rent_due": 1, "rent_debt": 6000})),
        money=(("treasury", 9000), ("factory", 9000)),
        seed=calm(1, (2,)),
        require=("events:evicted",),
    ),
    C(
        4,
        "CR4-R36-h1",
        line(12),
        ("c1", "events:bankrupt", "ledger:bus_cost"),
        # c1 rides to a factory with no cash and 13 broke days: it goes bankrupt in step 16.
        citizens=((1, 1, 1000, 0),),
        edits=(("job", 1, 2, 0), ("b", 2, {"broke_days": 13})),
        money=(("treasury", 9000),),
        seed=calm(1, (2,)),
        require=("events:bankrupt", "ledger:bus_fare"),
    ),
    # --- save and load on a suspended day ---
    C(
        4,
        "CR4-R41-h1",
        EDGE,
        ("hash", "save_is_hash", "bus_off_day", "ledger:bus_fare", "c1", "c2"),
        # Saved after day 1, when the treasury could not pay: day 2 has no buses.
        citizens=((1, 1, 1000, 0), (2, 2, 1000, 0)),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0)),
        seed=calm(3, (3,)),
        days=3,
        mode="resume",
        resume_at=1,
        require=("events:bus_suspended",),
    ),
    # --- composed: several citizens at different distances, 15 to 40 days ---
    C(
        4,
        "CR4-R48-c1",
        TOWN,
        ("hash", "bus_off_day", "treasury", "ledger:bus_cost", "events:bus_suspended"),
        # 12 citizens for 8 jobs: benefits drain the treasury, so some days it cannot pay.
        citizens=people(1, (1, 2, 3, 4), 1500, 30)
        + people(2, (5, 6, 7, 8), 3000, 10)
        + people(3, (9, 10, 11, 12), 200, 50),
        money=(("treasury", 1500), ("shop", 6000), ("factory", 9000), ("bank", 40000)),
        seed=calm(20, (4, 5)),
        days=20,
        require=("events:bus_suspended", "ledger:bus_cost"),
    ),
    C(
        4,
        "CR4-R48-c2",
        LONG,
        ("hash", "bus_off_day", "c1", "c5", "ledger:bus_fare"),
        citizens=people(1, (1, 2), 2500, 20)
        + people(2, (3, 4), 800, 40)
        + people(5, (5, 6, 7), 4000, 0)
        + people(1, (8, 9), 500, 0)
        + people(2, (10, 11), 500, 0)
        + people(5, (12,), 500, 0),
        money=(("treasury", 800), ("shop", 4000), ("factory", 6000), ("bank", 30000)),
        seed=calm(30, (3, 4)),
        days=30,
        require=("ledger:bus_fare", "events:bus_suspended"),
    ),
    C(
        4,
        "CR4-R47-c1",
        W,
        ("hash", "bus_off_day", "c1", "c2", "ledger:wage"),
        # W: L 23 to the only employer, a shop with 2 jobs: late by bus or not present.
        citizens=people(1, (1, 2), 3000, 20) + people(1, (3,), 120, 20),
        money=(("treasury", 2000), ("shop", 9000)),
        edits=(("stock", 2, 60),),
        seed=calm(15, (2,)),
        days=15,
        require=("ledger:bus_fare",),
    ),
    C(
        4,
        "CR4-R6-c1",
        FAR,
        ("hash", "bus_off_day", "events", "c4", "c6"),
        citizens=people(1, (1, 2), 1800, 30)
        + people(2, (3, 4), 600, 30)
        + people(4, (5, 6, 7, 8), 900, 60)
        + people(1, (9, 10), 300, 0),
        money=(("treasury", 3000), ("shop", 3000), ("factory", 5000), ("bank", 50000)),
        seed=calm(25, (3, 5)),
        days=25,
        require=("ledger:bus_fare",),
    ),
]
