"""Held-out scenarios of change request 3 (spec/changes/CR3.md), from stage 4 on.

Data only; the format is in scenario_kit.py. Expected values come from the reference engine at
each stage (generate_fixtures.py).

Citizens mostly start with hunger 60 so that nobody arrives (R38). Map A: home 1 and shop 2
share an entrance, home 5 is next to factory 3. Map N: one home, no business, so its tenant
stays jobless (benefits). Comments give the hand-worked numbers of the ticket.
"""

from scenario_kit import Scenario
from scenarios import A, B, C, D, N, draw, people


def calm(first: int, last: int, ids: tuple[int, ...], start: int = 0) -> int:
    """Lowest seed from `start` with no fire draw on days first..last for these businesses."""
    seed = start
    while any(draw(seed, d, "fire", i) % 120 == 0 for d in range(first, last + 1) for i in ids):
        seed += 1
    return seed


def due(ids: tuple[int, ...], day: int) -> tuple:
    """rent_due edits for housed citizens after a ("day", n) edit (I10: above the day)."""
    return tuple(("c", i, {"rent_due": day}) for i in ids)


SCENARIOS: list[Scenario] = [
    # --- R10 wage steps ---
    # Day 14: hired 6 -> 8 // 7 = 1 step (1050), hired 7 -> 1 step (1050), hired 8 -> 0 (1000).
    C(
        3,
        "CR3-R10-h1",
        A,
        ("ledger:wage", "ledger:income_tax"),
        citizens=people(5, (1, 2, 3), hunger=60),
        money=(("factory", 5000),),
        edits=(("day", 13), ("job", 1, 3, 6), ("job", 2, 3, 7), ("job", 3, 3, 8))
        + due((1, 2, 3), 14),
        require=("ledger:wage",),
    ),
    # Day 100: hired 0 -> 14 steps capped at 6 (1300); hired 58 -> 6 (1300); hired 59 -> 5 (1250).
    # The shop worker hired 93 -> 1 step (1050).
    C(
        3,
        "CR3-R10-h2",
        A,
        ("ledger:wage", "ledger:income_tax"),
        citizens=people(5, (1, 2, 3), hunger=60) + people(1, (4,), hunger=60),
        money=(("factory", 5000), ("shop", 5000)),
        edits=(("day", 99), ("job", 1, 3, 0), ("job", 2, 3, 58), ("job", 3, 3, 59))
        + (("job", 4, 2, 93), ("stock", 2, 50))
        + due((1, 2, 3, 4), 105),
        require=("ledger:wage",),
    ),
    # Factory 3 goes bankrupt on day 30 (broke_days 13, cash 0). c1 takes the shop job on day 31
    # and earns 1000 again; c2 at the shop since day 0 earns 1000 + 4 * 50 = 1200.
    C(
        3,
        "CR3-R10-h3",
        A,
        ("ledger:wage", "c1.hired_day", "c1.job", "events:bankrupt"),
        citizens=people(1, (1, 2), hunger=60),
        money=(("shop", 5000),),
        edits=(("day", 29), ("job", 1, 3, 0), ("job", 2, 2, 0), ("b", 3, {"broke_days": 13}))
        + due((1, 2), 35),
        seed=calm(30, 31, (2, 3)),
        days=2,
        require=("events:bankrupt",),
    ),
    # c1 is hired on day 50 (R5) and paid 1000 until day 56, 1050 from day 57 = 50 + 7.
    C(
        3,
        "CR3-R10-h4",
        A,
        ("ledger:wage", "c1.hired_day", "c1.week_gross"),
        citizens=people(5, (1,), hunger=60),
        money=(("factory", 20000),),
        edits=(("day", 49),) + due((1,), 56),
        seed=calm(50, 57, (2, 3)),
        days=8,
        require=("ledger:wage",),
    ),
    # --- R17 short wages ---
    # Day 21, both hired 0: 3 steps, 1150. Cash 1500: c1 1150 (tax 115), c2 350 (tax 35).
    # wages_short = 1150 - 350 = 800.
    C(
        3,
        "CR3-R17-h1",
        A,
        ("ledger:wage", "events:wages_short"),
        citizens=people(5, (1, 2), hunger=60),
        money=(("factory", 1500),),
        edits=(("day", 20), ("job", 1, 3, 0), ("job", 2, 3, 0)) + due((1, 2), 21),
        require=("events:wages_short",),
    ),
    # Day 50, hired 0: 1300. No cash: g = 0, nothing paid, wages_short 1300, week_gross stays 0.
    C(
        3,
        "CR3-R17-h2",
        A,
        ("events:wages_short", "c1.week_gross", "ledger:wage"),
        citizens=people(5, (1,), hunger=60),
        edits=(("day", 49), ("job", 1, 3, 0)) + due((1,), 56),
        require=("events:wages_short",),
    ),
    # Day 14, both hired 0: 1100. c2 (home 4) cannot reach work: (1,0) and (2,1) are closed.
    # Cash 600: c1 g = 600, tax 60; wages_short = 500 (the absent c2 is not counted).
    C(
        3,
        "CR3-R17-h3",
        A,
        ("ledger:wage", "events:wages_short"),
        citizens=((1, 5, 0, 60), (2, 4, 0, 60)),
        money=(("factory", 600),),
        edits=(
            ("day", 13),
            ("job", 1, 3, 0),
            ("job", 2, 3, 0),
            ("road", 1, 0, 0),
            ("road", 2, 1, 0),
        )
        + due((1, 2), 14),
        require=("events:wages_short",),
    ),
    # Hiring order with raises: c3 hired 2 (day 16: 2 steps, 1100) is paid before c1 and c2
    # hired 10 (0 steps, 1000). Cash 1600: c3 1100, c1 500, c2 0. wages_short 500 + 1000 = 1500.
    C(
        3,
        "CR3-R17-h4",
        A,
        ("ledger:wage", "ledger:income_tax", "events:wages_short"),
        citizens=people(5, (1, 2, 3), hunger=60),
        money=(("factory", 1600),),
        edits=(("day", 15), ("job", 1, 3, 10), ("job", 2, 3, 10), ("job", 3, 3, 2))
        + due((1, 2, 3), 21),
        require=("events:wages_short",),
    ),
    # --- R31 borrowing ---
    # Day 21, both hired 0: 1150 each, bill 2300, present or not (c2 cannot reach
    # work: (1,0) and (2,1) are closed).
    # Cash 2250 < 2300: loan 3 * 3500 = 10500 from bank 1.
    C(
        3,
        "CR3-R31-h1",
        A,
        ("ledger:loan", "b3.loan"),
        citizens=((1, 5, 0, 60), (2, 4, 0, 60)),
        money=(("factory", 2250), ("bank", 50000)),
        edits=(
            ("day", 20),
            ("job", 1, 3, 0),
            ("job", 2, 3, 0),
            ("road", 1, 0, 0),
            ("road", 2, 1, 0),
        )
        + (("b", 3, {"revenue": [500] * 7}),)
        + due((1, 2), 21),
        require=("ledger:loan",),
    ),
    # Shop 2 (bank 2), day 21, both hired 7: 2 steps, bill 2200, cash 2150. want 42000; bank 2
    # holds 25000, bank 1 helps min(17000, 75000 - 20000) = 17000: interbank 17000, loan 42000.
    C(
        3,
        "CR3-R31-h2",
        A,
        ("ledger:interbank", "ledger:loan", "banks"),
        citizens=people(1, (1, 2), hunger=60),
        money=(("shop", 2150), ("bank", 100000)),
        edits=(("day", 20), ("job", 1, 2, 7), ("job", 2, 2, 7))
        + (("b", 2, {"revenue": [2000] * 7}),)
        + due((1, 2), 21),
        require=("ledger:loan",),
    ),
    # Cash exactly the raised bill (2 * 1100 = 2200): not below it, no loan. Wages show the rise.
    C(
        3,
        "CR3-R31-h3",
        A,
        ("ledger:loan", "ledger:wage", "b3.loan"),
        citizens=people(5, (1, 2), hunger=60),
        money=(("factory", 2200), ("bank", 50000)),
        edits=(("day", 15), ("job", 1, 3, 0), ("job", 2, 3, 1))
        + (("b", 3, {"revenue": [1000] * 7}),)
        + due((1, 2), 21),
        require=("ledger:wage",),
    ),
    # Day 45: c1 hired 0 (1300), c2 hired 45 (1000): bill 2300, cash 2299 -> loan 3 * 2800 = 8400.
    C(
        3,
        "CR3-R31-h4",
        A,
        ("b3.loan", "ledger:loan"),
        citizens=people(5, (1, 2), hunger=60),
        money=(("factory", 2299), ("bank", 50000)),
        edits=(("day", 44), ("job", 1, 3, 0), ("job", 2, 3, 44))
        + (("b", 3, {"revenue": [400] * 7}),)
        + due((1, 2), 49),
        require=("ledger:loan",),
    ),
    # --- R14 income tax ---
    # Band 1 -> 2: week 4300 / 430, g = 1100 (day 16, hired 0). T(5400) = 580: tax 150, net 950.
    C(
        3,
        "CR3-R14-h1",
        A,
        ("ledger:wage", "ledger:income_tax", "c1.week_gross", "c1.week_tax"),
        citizens=people(5, (1,), hunger=60),
        money=(("factory", 5000),),
        edits=(("day", 15), ("job", 1, 3, 0), ("c", 1, {"week_gross": 4300, "week_tax": 430}))
        + due((1,), 21),
        require=("ledger:income_tax",),
    ),
    # Band 2 -> 3: week 6200 / 740, g = 1300 (day 50, hired 0). T(7500) = 1075: tax 335, net 965.
    C(
        3,
        "CR3-R14-h2",
        A,
        ("ledger:wage", "ledger:income_tax", "c1.week_gross", "c1.week_tax"),
        citizens=people(5, (1,), hunger=60),
        money=(("factory", 5000),),
        edits=(("day", 49), ("job", 1, 3, 0), ("c", 1, {"week_gross": 6200, "week_tax": 740}))
        + due((1,), 56),
        require=("ledger:income_tax",),
    ),
    # Floors: week 6999 / T(6999) = 899, short wage g = 137. T(7136) = 900 + 136 * 35 // 100
    # = 947: tax 48, net 89. (Each part of the payment floored alone would give 0 + 47.)
    C(
        3,
        "CR3-R14-h3",
        A,
        ("ledger:wage", "ledger:income_tax", "c1.week_tax", "events:wages_short"),
        citizens=people(5, (1,), hunger=60),
        money=(("factory", 137),),
        edits=(("job", 1, 3, 0), ("c", 1, {"week_gross": 6999, "week_tax": 899})),
        require=("ledger:income_tax",),
    ),
    # Tax 0: g = 9, T(9) = 0. Wage 9, no income_tax entry, week_gross 9, week_tax 0.
    C(
        3,
        "CR3-R14-h4",
        A,
        ("ledger:wage", "ledger:income_tax", "c1.week_gross", "c1.week_tax"),
        citizens=people(5, (1,), hunger=60),
        money=(("factory", 9),),
        edits=(("job", 1, 3, 0),),
        require=("ledger:wage",),
    ),
    # A real job change inside a week: shop 2 goes bankrupt on day 9, c1 takes the factory job on
    # day 10 with week 5800 / 660 kept. Days 10-13 at 1000: taxes 200, 320, 350, 350.
    C(
        3,
        "CR3-R14-h5",
        A,
        ("ledger:income_tax", "c1.week_gross", "c1.week_tax", "c1.job"),
        citizens=people(1, (1,), hunger=60),
        money=(("factory", 10000),),
        edits=(("day", 8), ("job", 1, 2, 0), ("b", 2, {"broke_days": 13}))
        + (("c", 1, {"week_gross": 5800, "week_tax": 660}),)
        + due((1,), 14),
        seed=calm(9, 13, (2, 3)),
        days=5,
        require=("ledger:income_tax",),
    ),
    # --- R46 end of the tax week ---
    # Day 7: week 2000 / 200, short g = 999: T(2999) - T(2000) = 99. 2999 < 3000: refund 299.
    C(
        3,
        "CR3-R46-h1",
        A,
        ("ledger:tax_refund", "c1"),
        citizens=people(5, (1,), cash=2000, hunger=60),
        money=(("factory", 999), ("treasury", 1000)),
        edits=(("day", 6), ("job", 1, 3, 1), ("c", 1, {"week_gross": 2000, "week_tax": 200})),
        require=("ledger:tax_refund",),
    ),
    # Day 7: week 2500 / 250, short g = 500: exactly 3000, no refund; keys reset.
    C(
        3,
        "CR3-R46-h2",
        A,
        ("ledger:tax_refund", "c1.week_gross", "c1.week_tax", "treasury"),
        citizens=people(5, (1,), cash=2000, hunger=60),
        money=(("factory", 500), ("treasury", 1000)),
        edits=(("day", 6), ("job", 1, 3, 1), ("c", 1, {"week_gross": 2500, "week_tax": 250})),
        require=("ledger:income_tax",),
    ),
    # Day 14, homeless c1 owed 100, treasury 99: no refund, keys reset anyway.
    C(
        3,
        "CR3-R46-h3",
        N,
        ("ledger:tax_refund", "treasury", "c1.week_gross", "c1.week_tax"),
        citizens=((1, 1, 0, 0),),
        money=(("treasury", 99),),
        edits=(("day", 13), ("c", 1, {"home": None, "rent_due": None}))
        + (("c", 1, {"week_gross": 1000, "week_tax": 100}),),
    ),
    # Day 21, homeless c2 (2400 / 240) is refunded 240. The housed jobless c1 gets the benefit.
    C(
        3,
        "CR3-R46-h4",
        N,
        ("ledger:tax_refund", "ledger:benefit", "c2"),
        citizens=((1, 1, 0, 60), (2, 1, 0, 0)),
        money=(("treasury", 2000),),
        edits=(("day", 20), ("c", 2, {"home": None, "rent_due": None}))
        + (("c", 2, {"week_gross": 2400, "week_tax": 240}),)
        + due((1,), 21),
        require=("ledger:tax_refund",),
    ),
    # c1 (homeless, unhappy_days 6) departs on day 6 and keeps week 1200 / 120 through day 7;
    # c2 (homeless, 800 / 80) is refunded on day 7.
    C(
        3,
        "CR3-R46-h5",
        N,
        ("c1", "ledger:tax_refund", "events:departed"),
        citizens=((1, 1, 0, 60), (2, 1, 0, 0)),
        money=(("treasury", 5000),),
        edits=(("day", 5),)
        + (("c", 1, {"home": None, "rent_due": None, "unhappy_days": 6}),)
        + (("c", 1, {"week_gross": 1200, "week_tax": 120}),)
        + (("c", 2, {"home": None, "rent_due": None, "week_gross": 800, "week_tax": 80}),),
        days=2,
        require=("events:departed", "ledger:tax_refund"),
    ),
    # Day 7, map N: c1 is housed and jobless, cash 300, rent_debt 3200, week 2900 / 290.
    # Benefit 800, refund 290: cash 1390. Rent: owed 4600, paid 390, debt 4210 + 210 = 4420,
    # not above 4500: no eviction. Without the refund first: 4725, evicted.
    C(
        3,
        "CR3-R46-h6",
        N,
        ("events", "c1", "ledger"),
        citizens=((1, 1, 300, 60),),
        money=(("treasury", 5000),),
        edits=(("day", 6), ("c", 1, {"rent_debt": 3200, "week_gross": 2900, "week_tax": 290})),
        require=("ledger:tax_refund", "events:rent_missed"),
    ),
    # --- R40 the treasury's order ---
    # Day 7, treasury 1000: benefit c1 800 (200 left); refunds by id: c2 100 (100 left),
    # c3 80 (20 left), c4 50 skipped, c5 20 paid (0 left).
    C(
        3,
        "CR3-R40-h1",
        N,
        ("ledger", "treasury"),
        citizens=((1, 1, 0, 60),) + people(1, (2, 3, 4, 5)),
        money=(("treasury", 1000),),
        edits=(("day", 6),)
        + tuple(("c", i, {"home": None, "rent_due": None}) for i in (2, 3, 4, 5))
        + (("c", 2, {"week_gross": 1000, "week_tax": 100}),)
        + (("c", 3, {"week_gross": 800, "week_tax": 80}),)
        + (("c", 4, {"week_gross": 500, "week_tax": 50}),)
        + (("c", 5, {"week_gross": 300, "week_tax": 20}),),
        require=("ledger:benefit", "ledger:tax_refund"),
    ),
    # Day 14, treasury 500: the benefit (800) is skipped, the later refund of 300 is paid.
    C(
        3,
        "CR3-R40-h2",
        N,
        ("ledger", "treasury"),
        citizens=((1, 1, 0, 60), (2, 1, 0, 0)),
        money=(("treasury", 500),),
        edits=(("day", 13), ("c", 2, {"home": None, "rent_due": None}))
        + (("c", 2, {"week_gross": 2000, "week_tax": 300}),)
        + due((1,), 14),
        require=("ledger:tax_refund",),
    ),
    # Day 7, treasury 5100, road (0,1) at condition 100: the refund of 200 comes first, so
    # 4900 is left and the repair (5000) is skipped.
    C(
        3,
        "CR3-R40-h3",
        N,
        ("ledger", "roads"),
        citizens=((1, 1, 0, 0),),
        money=(("treasury", 5100),),
        road_condition=((0, 1, 100),),
        edits=(("day", 6), ("c", 1, {"home": None, "rent_due": None}))
        + (("c", 1, {"week_gross": 2000, "week_tax": 200}),),
        require=("ledger:tax_refund",),
    ),
    # Day 10 is not the end of a tax week: no refund, the keys stay.
    C(
        3,
        "CR3-R40-h4",
        N,
        ("ledger", "c1.week_gross", "c1.week_tax", "treasury"),
        citizens=((1, 1, 0, 0),),
        money=(("treasury", 5000),),
        edits=(("day", 9), ("c", 1, {"home": None, "rent_due": None}))
        + (("c", 1, {"week_gross": 1500, "week_tax": 150}),),
    ),
    # --- composed: several tax weeks and raises ---
    C(
        3,
        "CR3-R14-k1",
        A,
        ("hash", "ledger:income_tax", "ledger:tax_refund", "citizens"),
        citizens=people(1, (1, 2, 3), 3000, 50) + people(5, (4, 5, 6), 3000, 50),
        money=(("shop", 20000), ("factory", 30000), ("treasury", 5000), ("bank", 50000)),
        seed=calm(1, 30, (2, 3)),
        days=30,
        require=("ledger:income_tax",),
    ),
    C(
        3,
        "CR3-R46-k2",
        A,
        ("hash", "ledger:tax_refund", "events:wages_short", "treasury"),
        citizens=people(5, (1, 2, 3, 4), 2000, 60) + people(1, (5, 6), 2000, 60),
        money=(("factory", 9000), ("shop", 3000), ("treasury", 20000)),
        seed=calm(1, 21, (2, 3)),
        days=21,
        require=("ledger:tax_refund", "events:wages_short"),
    ),
    C(
        3,
        "CR3-R10-k3",
        D,
        ("hash", "ledger:wage", "citizens"),
        citizens=people(1, (1, 2, 3), 5000, 60) + people(5, (4, 5, 6), 5000, 60),
        money=(("shop", 40000), ("factory", 50000), ("treasury", 10000)),
        edits=(("day", 30),)
        + (("job", 1, 4, 0), ("job", 2, 4, 5), ("job", 3, 3, 12))
        + (("job", 4, 4, 20), ("job", 5, 4, 28), ("job", 6, 3, 30))
        + due((1, 2, 3, 4, 5, 6), 35),
        seed=calm(31, 50, (3, 4)),
        days=20,
        require=("ledger:wage",),
    ),
    C(
        3,
        "CR3-R31-k4",
        B,
        ("hash", "ledger:loan", "ledger:tax_refund", "banks"),
        citizens=people(1, (1, 2, 3), 2500, 50) + people(4, (4, 5, 6), 2500, 50),
        money=(("shop", 2500), ("factory", 4000), ("treasury", 8000), ("bank", 100000)),
        edits=(("b", 5, {"revenue": [1500] * 7}), ("b", 2, {"revenue": [800] * 7})),
        seed=calm(1, 35, (2, 3, 5)),
        days=35,
        require=("ledger:income_tax",),
    ),
    C(
        3,
        "CR3-R46-k5",
        A,
        ("hash", "save_is_hash", "citizens", "ledger:tax_refund"),
        citizens=people(5, (1, 2, 3), 1500, 60) + people(1, (4,), 1500, 60),
        money=(("factory", 12000), ("shop", 2500), ("treasury", 6000)),
        seed=calm(1, 18, (2, 3)),
        days=18,
        mode="resume",
        resume_at=10,
        require=("ledger:income_tax",),
    ),
]
