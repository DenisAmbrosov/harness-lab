"""Held-out rule scenarios (data only; see scenario_kit.py for the format).

Different situations from visible_tests/, 3-5 per rule. Expected values are not written here:
generate_fixtures.py takes them from the reference engine.
"""

import hashlib
from typing import Any

from scenario_kit import Scenario

# A: home 1 (0,0), shop 2 (0,2), factory 3 (0,4), home 4 (2,0), home 5 (2,4).
#    Entrances: 1 and 2 at (0,1), 3 at (0,3), 4 at (1,0), 5 at (1,4).
A = ("H#S#F", "#####", "H#.#H")
# B: park (0,0), home 1 (0,2), shop 2 (0,4), shop 3 (2,0), home 4 (2,2), factory 5 (2,4).
#    Every entrance is on row 1. Home 1 is 2 from the park, home 4 is 4 away.
B = ("P.H.S", "#####", "S.H.F")
# D: home 1, home 2, shop 3, factory 4, home 5 on row 0; the road is row 1.
D = ("H.H.S.F.H", "#########")
# D2: shop 1, home 2, shop 3, factory 4 on row 0; road row 1. Home 2 is 2 from both shops.
D2 = ("S.H.S.F", "#######")
# Q: shops 1, 2, 3, 4 around one road column.
Q = ("S#S", "S#S")
# R: home 1 and factory 2; closing (0,1) moves the home's entrance to (1,0).
R = ("H##", "#.#", "###", ".F.")
# N: home 1 alone on a road.
N = ("H#",)
# W: two homes far apart from a shop: commute 23.
W = ("H" + "." * 22 + "S", "#" * 24)


def tier_of(rule: str) -> int:
    number = int(rule[1:])
    return 1 if number <= 13 else 2 if number <= 29 else 3


def draw(seed: int, day: int, kind: str, ident: int) -> int:
    text = f"{seed}:{day}:{kind}:{ident}"
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest(), 16)


def fire_seed(day: int, bid: int, ids: tuple[int, ...], days: int) -> int:
    """Lowest seed where `bid` catches fire on `day` and no other listed business burns."""
    for seed in range(100000):
        fires = {
            (d, i) for d in range(1, days + 1) for i in ids if draw(seed, d, "fire", i) % 120 == 0
        }
        if fires == {(day, bid)}:
            return seed
    raise RuntimeError("no seed")


def S(sid: str, tiles: tuple[str, ...], check: tuple[str, ...], **kw: Any) -> Scenario:
    rule = sid.split("-")[0]
    return Scenario(id=sid, tier=tier_of(rule), rule=rule, tiles=tiles, check=check, **kw)


def C(cr: int, sid: str, tiles: tuple[str, ...], check: tuple[str, ...], **kw: Any) -> Scenario:
    """A scenario of change request `cr`: id "CR2-R31-h1", tier 4, from stage cr + 1 on."""
    _, rule, _ = sid.split("-", 2)
    assert sid.startswith(f"CR{cr}-"), sid
    kw.setdefault("stage", cr + 1)
    return Scenario(id=sid, tier=4, rule=rule, tiles=tiles, check=check, **kw)


def people(home: int, ids: range | tuple[int, ...], cash: int = 0, hunger: int = 0) -> tuple:
    return tuple((i, home, cash, hunger) for i in ids)


SCENARIOS: list[Scenario] = [
    # --- R1 load ---
    S(
        "R1-h1",
        D,
        ("all_ledger", "next_ids", "homes", "c2", "c9", "b3", "b4"),
        citizens=((4, 5, 700, 0), (2, 1, 0, 10), (9, 2, 300, 50)),
        money=(("bank", 500), ("shop", 250)),
        business_cash=((0, 6, 40),),
        days=0,
    ),
    S(
        "R1-h2",
        B,
        ("c1.happiness", "c2.happiness", "c3.happiness", "businesses"),
        citizens=((1, 1, 0, 0), (2, 1, 0, 37), (3, 4, 0, 11)),
        days=0,
    ),
    S(
        "R1-h3",
        A,
        ("roads", "next_ids", "all_ledger", "treasury", "outside"),
        money=(("treasury", 7), ("factory", 3)),
        road_condition=((1, 2, 1), (0, 3, 999)),
        days=0,
    ),
    S(
        "R1-h4",
        ("SH.", "...", "F#H"),
        ("homes", "b1", "b3", "next_ids", "all_ledger"),
        citizens=((3, 2, 5, 100),),
        money=(("shop", 100), ("factory", 200)),
        days=0,
    ),
    # --- R2 ledger ---
    S(
        "R2-h1",
        A,
        ("ledger",),
        citizens=people(1, (1, 2, 3), 2000, 50),
        money=(("shop", 3000),),
        days=2,
    ),
    S(
        "R2-h2",
        D,
        ("ledger",),
        citizens=people(2, (1, 2), 3000, 30),
        money=(("shop", 9000), ("factory", 2000)),
        edits=(("stock", 4, 40),),
    ),
    S(
        "R2-h3",
        B,
        ("ledger", "all_ledger"),
        citizens=people(1, (1, 2, 3), 1500, 45) + people(4, (4, 5), 900, 10),
        money=(("shop", 4000), ("factory", 6000), ("treasury", 3000)),
        days=3,
    ),
    # --- R3 roads only ---
    S("R3-h1", ("H.S", "#.#", "###"), ("c1.commute", "c1.job"), citizens=((1, 1, 0, 0),)),
    S(
        "R3-h2",
        ("S.H##S", "#.#...", "#.#...", "###..."),
        ("c1.job", "c1.commute"),
        citizens=((1, 2, 0, 0),),
    ),
    S(
        "R3-h3",
        ("H.#S", "..#H"),
        ("c1.hunger", "c1.job", "ledger:food", "c2.job"),
        citizens=((1, 1, 2000, 60), (2, 3, 0, 0)),
        edits=(("stock", 2, 50),),
    ),
    S("R3-h4", D, ("c1.commute", "roads"), citizens=((1, 1, 0, 0),), edits=(("job", 1, 4, 0),)),
    # --- R4 hunger ---
    S(
        "R4-h1",
        N,
        ("c1.hunger", "c2.hunger", "c3.hunger"),
        citizens=((1, 1, 0, 0), (2, 1, 0, 85), (3, 1, 0, 100)),
    ),
    S("R4-h2", N, ("c1.hunger", "c2.hunger"), citizens=((1, 1, 0, 0), (2, 1, 0, 30)), days=3),
    S(
        "R4-h3",
        N,
        ("c1.hunger", "c2.hunger"),
        citizens=((1, 1, 0, 10), (2, 1, 0, 10)),
        edits=(("c", 1, {"status": "departed", "home": None}), ("c", 2, {"home": None})),
    ),
    S(
        "R4-h4",
        D,
        ("c1.hunger", "ledger:food"),
        citizens=((1, 2, 3000, 25), (2, 2, 0, 0)),
        edits=(("job", 2, 3, 0), ("stock", 3, 50)),
    ),
    # --- R5 jobs ---
    S("R5-h1", D2, ("c1.job", "c2.job", "c3.job", "events:hired"), citizens=people(2, (1, 2, 3))),
    S(
        "R5-h2",
        D,
        ("c1.job", "c2.job", "c3.job", "c4.job", "c5.job", "c6.job"),
        citizens=people(1, (1, 2, 3, 4)) + people(5, (5, 6)),
    ),
    S(
        "R5-h3",
        D,
        ("c1.job", "c1.hired_day", "c2.job", "c2.hired_day", "events:hired"),
        citizens=people(1, (1, 2)),
        edits=(("day", 4), ("job", 1, 4, 2)),
    ),
    S(
        "R5-h4",
        ("H#S", "...", "F.."),
        ("c1.job", "c2.job", "c3.job"),
        citizens=people(1, (1, 2, 3)),
    ),
    # --- R6 going to work ---
    S(
        "R6-h1",
        A,
        ("c1.commute", "c2.commute", "c3.commute"),
        citizens=((1, 4, 0, 0), (2, 5, 0, 0), (3, 1, 0, 0)),
        edits=(("job", 1, 2, 0), ("job", 2, 3, 0), ("job", 3, 3, 0)),
    ),
    S(
        "R6-h2",
        A,
        ("c1.commute", "c1.job"),
        citizens=((1, 1, 0, 0),),
        edits=(("job", 1, 2, 0), ("b", 2, {"fire_until": 5})),
    ),
    S("R6-h3", N, ("c1.commute",), citizens=((1, 1, 0, 0),), edits=(("c", 1, {"commute": 7}),)),
    S("R6-h4", D, ("roads", "c1.commute"), citizens=((1, 5, 0, 0),), edits=(("job", 1, 4, 0),)),
    # --- R7 production ---
    S(
        "R7-h1",
        A,
        ("b3.stock", "b3.produced"),
        citizens=((1, 1, 0, 0), (2, 1, 0, 0), (3, 4, 0, 0)),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0), ("job", 3, 3, 0)),
    ),
    S(
        "R7-h2",
        A,
        ("b3.produced", "c1.commute"),
        citizens=((1, 1, 0, 0), (2, 5, 0, 0)),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0), ("road", 1, 1, 0)),
    ),
    S(
        "R7-h3",
        A,
        ("b3.stock", "b3.produced"),
        citizens=people(1, (1, 2, 3, 4)) + people(4, (5, 6)),
        edits=tuple(("job", i, 3, 0) for i in range(1, 7)) + (("stock", 3, 198),),
    ),
    S(
        "R7-h4",
        A,
        ("b3.produced",),
        citizens=people(1, (1, 2)),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0), ("b", 3, {"fire_until": 3})),
    ),
    # --- R8 wholesale ---
    S(
        "R8-h1",
        ("F.S.F", "#####", "H...."),
        ("ledger:wholesale", "b1.stock", "b3.stock", "b2.bought"),
        citizens=((1, 4, 0, 0),),
        money=(("shop", 20000),),
        edits=(("job", 1, 2, 0), ("stock", 1, 5), ("stock", 3, 50)),
    ),
    S(
        "R8-h2",
        A,
        ("ledger:wholesale", "b2.stock", "b3.sold"),
        citizens=((1, 1, 0, 0),),
        money=(("shop", 1400),),
        edits=(("job", 1, 2, 0), ("stock", 3, 100)),
    ),
    S(
        "R8-h3",
        A,
        ("ledger:wholesale", "b2.stock"),
        money=(("shop", 9000),),
        edits=(("stock", 3, 100),),
    ),
    S(
        "R8-h4",
        ("F.S.F", "#####", "H...."),
        ("ledger:wholesale",),
        citizens=((1, 4, 0, 0),),
        money=(("shop", 20000),),
        edits=(("job", 1, 2, 0), ("stock", 1, 50), ("stock", 3, 50), ("b", 1, {"fire_until": 3})),
    ),
    S(
        "R8-h5",
        A,
        ("ledger:wholesale", "b2.stock", "b2.bought"),
        citizens=((1, 1, 0, 0),),
        money=(("shop", 60000),),
        edits=(("job", 1, 2, 0), ("stock", 3, 100), ("stock", 2, 25)),
    ),
    # --- R9 meals ---
    S(
        "R9-h1",
        D2,
        ("ledger:food", "c1.hunger", "b3.sold", "b1.sold"),
        citizens=((1, 2, 5000, 60), (2, 2, 0, 0), (3, 2, 0, 0)),
        edits=(("job", 2, 1, 0), ("job", 3, 3, 0), ("stock", 3, 40)),
    ),
    S(
        "R9-h2",
        D2,
        ("ledger:food",),
        citizens=((1, 2, 5000, 60), (2, 2, 0, 0), (3, 2, 0, 0)),
        edits=(
            ("job", 2, 1, 0),
            ("job", 3, 3, 0),
            ("stock", 1, 40),
            ("stock", 3, 40),
            ("b", 1, {"price": 1000}),
            ("b", 3, {"price": 700}),
        ),
    ),
    S(
        "R9-h3",
        A,
        ("c1.hunger", "c2.hunger", "ledger:food"),
        citizens=((1, 1, 3000, 20), (2, 1, 3000, 21)),
        edits=(("job", 1, 2, 0), ("stock", 2, 50)),
    ),
    S("R9-h4", D, ("roads", "c1.hunger"), citizens=((1, 1, 3000, 60),), edits=(("stock", 3, 50),)),
    S(
        "R9-h5",
        A,
        ("ledger:food", "c1.hunger", "c2.hunger"),
        citizens=((1, 1, 5000, 80), (2, 1, 0, 0)),
        edits=(("c", 1, {"home": None}), ("job", 2, 2, 0), ("stock", 2, 50)),
    ),
    # --- R10 wages ---
    S(
        "R10-h1",
        A,
        ("ledger:wage",),
        citizens=((1, 1, 0, 0), (2, 5, 0, 0)),
        money=(("shop", 5000), ("factory", 5000)),
        edits=(("job", 1, 2, 0), ("job", 2, 3, 0)),
    ),
    S(
        "R10-h2",
        A,
        ("ledger:wage", "c1.job"),
        citizens=((1, 1, 0, 0), (2, 5, 0, 0)),
        money=(("shop", 5000), ("factory", 5000)),
        edits=(("job", 1, 2, 0), ("job", 2, 3, 0), ("b", 2, {"fire_until": 1})),
    ),
    S(
        "R10-h3",
        A,
        ("ledger:wage", "events:wages_short"),
        citizens=((1, 5, 0, 0),),
        money=(("factory", 1500),),
        edits=(("job", 1, 3, 0),),
        days=2,
    ),
    S(
        "R10-h4",
        A,
        ("ledger:wage", "c1.hired_day"),
        citizens=((1, 1, 0, 0),),
        money=(("shop", 3000),),
    ),
    # --- R11 rent ---
    S(
        "R11-h1",
        N,
        ("ledger:rent", "c1.cash", "c2.cash"),
        citizens=((1, 1, 1400, 0), (2, 1, 5000, 0)),
        edits=(("day", 13),),
    ),
    S(
        "R11-h2",
        N,
        ("ledger:rent",),
        citizens=((1, 1, 5000, 0), (2, 1, 5000, 0)),
        edits=(("day", 6), ("c", 1, {"home": None})),
    ),
    S("R11-h3", N, ("ledger:rent",), citizens=((1, 1, 3000, 0),), days=8),
    S(
        "R11-h4",
        N,
        ("ledger:rent", "c1.missed_rent"),
        citizens=((1, 1, 1500, 0),),
        edits=(("day", 20),),
    ),
    # --- R12 events ---
    S(
        "R12-h1",
        A,
        ("events",),
        citizens=people(1, (1, 2, 3)) + ((4, 4, 0, 0),),
        money=(("shop", 1000),),
    ),
    S(
        "R12-h2",
        A,
        ("events",),
        money=(("treasury", 9000),),
        citizens=((1, 4, 0, 0),),
        road_condition=((1, 0, 1), (1, 3, 120)),
        edits=(("job", 1, 2, 0),),
    ),
    S("R12-h3", N, ("events:arrived", "events"), citizens=((1, 1, 0, 0),), days=2),
    S(
        "R12-h4",
        B,
        ("events",),
        citizens=people(1, (1, 2, 3), 2000, 45),
        money=(("shop", 1100), ("factory", 2000)),
        days=3,
    ),
    # --- R13 state ---
    S(
        "R13-h1",
        A,
        ("state",),
        citizens=people(1, (1, 2)) + people(5, (3,)),
        money=(("shop", 2500),),
        days=2,
    ),
    S("R13-h2", B, ("state",), citizens=people(4, (2, 7), 100, 99), days=0),
    S(
        "R13-h3",
        B,
        ("state",),
        citizens=people(1, (1, 2, 3), 2000, 45),
        money=(("shop", 1100), ("factory", 2000), ("bank", 50000)),
        days=3,
    ),
    # --- R14 income tax ---
    S(
        "R14-h1",
        A,
        ("ledger:income_tax", "treasury"),
        citizens=people(1, (1, 2, 3)),
        money=(("shop", 5000), ("factory", 5000)),
    ),
    S(
        "R14-h2",
        A,
        ("ledger:wage", "ledger:income_tax"),
        citizens=people(5, (1, 2)),
        money=(("factory", 1999),),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0)),
    ),
    S(
        "R14-h3",
        A,
        ("ledger:wage", "ledger:income_tax"),
        citizens=people(5, (1,)),
        money=(("factory", 15),),
        edits=(("job", 1, 3, 0),),
    ),
    S(
        "R14-h4",
        A,
        ("ledger",),
        citizens=people(5, (1, 2)),
        money=(("factory", 1200),),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0)),
    ),
    # --- R15 sales tax ---
    *[
        S(
            f"R15-h{n}",
            A,
            ("ledger:food", "ledger:sales_tax", "b2.price"),
            citizens=((1, 1, 3000, 60),),
            edits=(("job", 1, 2, 0), ("stock", 2, stock), ("b", 2, {"price": price})),
        )
        for n, (price, stock) in enumerate(((1000, 50), (700, 50), (735, 50), (999, 10)), start=1)
    ],
    # --- R16 rounding ---
    S(
        "R16-h1",
        A,
        ("ledger",),
        citizens=people(5, (1,)),
        money=(("factory", 9),),
        edits=(("job", 1, 3, 0),),
    ),
    S(
        "R16-h2",
        A,
        ("all_ledger",),
        citizens=((1, 1, 0, 0), (2, 4, 7, 0)),
        money=(("bank", 1),),
        days=0,
    ),
    S(
        "R16-h3",
        A,
        ("ledger:wholesale", "b2.stock"),
        citizens=((1, 1, 0, 0),),
        money=(("shop", 499),),
        edits=(("job", 1, 2, 0), ("stock", 3, 100)),
    ),
    S(
        "R16-h4",
        N,
        ("ledger:departure", "events:departed"),
        citizens=((1, 1, 0, 90),),
        edits=(("c", 1, {"home": None, "unhappy_days": 6}),),
    ),
    # --- R17 short wages ---
    S(
        "R17-h1",
        A,
        ("ledger:wage", "events:wages_short"),
        citizens=people(5, (1, 2, 3)),
        money=(("factory", 2500),),
        edits=(("day", 3), ("job", 1, 3, 2), ("job", 2, 3, 2), ("job", 3, 3, 1)),
    ),
    S(
        "R17-h2",
        A,
        ("ledger:wage", "events:wages_short"),
        citizens=people(5, (1, 2)),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0)),
    ),
    S(
        "R17-h3",
        A,
        ("ledger:wage", "events:wages_short"),
        citizens=((1, 1, 0, 0), (2, 5, 0, 0)),
        money=(("factory", 500),),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0), ("road", 1, 1, 0)),
    ),
    S(
        "R17-h4",
        A,
        ("events:wages_short",),
        citizens=((1, 1, 0, 0), (2, 5, 0, 0)),
        money=(("factory", 300), ("shop", 700)),
        edits=(("job", 1, 2, 0), ("job", 2, 3, 0)),
    ),
    # --- R18 shop prices ---
    S(
        "R18-h1",
        Q,
        ("b1.price", "b2.price", "b3.price", "b4.price"),
        edits=(("stock", 1, 20), ("stock", 2, 19), ("stock", 3, 100), ("stock", 4, 101)),
    ),
    S("R18-h2", Q, ("b1.price",), days=3),
    S("R18-h3", Q, ("b1.price",), edits=(("stock", 1, 150), ("b", 1, {"price": 750})), days=2),
    S(
        "R18-h4",
        A,
        ("b2.price", "b2.stock"),
        citizens=((1, 1, 0, 0),),
        money=(("shop", 50000),),
        edits=(("job", 1, 2, 0), ("stock", 2, 10), ("stock", 3, 100)),
    ),
    # --- R19 spoilage ---
    S(
        "R19-h1",
        Q,
        ("b1.stock", "b1.lost", "b2.stock", "b2.lost", "b3.stock", "b3.lost", "b4.stock"),
        edits=(("stock", 1, 1), ("stock", 2, 51), ("stock", 3, 200), ("stock", 4, 49)),
    ),
    S(
        "R19-h2",
        D,
        ("b3.stock", "b3.lost", "b3.sold"),
        citizens=((1, 2, 3000, 60), (2, 2, 3000, 60), (3, 1, 0, 0)),
        edits=(("job", 3, 3, 0), ("stock", 3, 3)),
    ),
    S("R19-h3", Q, ("b1.stock", "b1.lost"), edits=(("stock", 1, 100),), days=3),
    # --- R20 cash cap ---
    S(
        "R20-h1",
        A,
        ("ledger:profit_tax",),
        money=(("shop", 65000), ("factory", 80000)),
    ),
    S(
        "R20-h2",
        A,
        ("ledger:profit_tax", "b3.cash"),
        citizens=((1, 5, 0, 0),),
        money=(("factory", 61500),),
        edits=(("job", 1, 3, 0),),
    ),
    S(
        "R20-h3",
        A,
        ("ledger:profit_tax",),
        money=(("shop", 60000), ("factory", 60001)),
    ),
    # --- R21 benefits ---
    S(
        "R21-h1",
        N,
        ("ledger:benefit", "treasury"),
        citizens=people(1, (1, 2, 3, 4)),
        money=(("treasury", 2400),),
    ),
    S(
        "R21-h2",
        N,
        ("ledger:benefit",),
        citizens=people(1, (1, 2)),
        money=(("treasury", 5000),),
        edits=(("c", 1, {"home": None}),),
    ),
    S(
        "R21-h3",
        A,
        ("ledger:benefit", "c9.job"),
        citizens=people(1, (1, 2, 3, 4)) + people(4, (5, 6, 7, 8)) + people(5, (9,)),
        money=(("shop", 20000), ("factory", 9000)),
    ),
    S("R21-h4", N, ("ledger:benefit",), citizens=people(1, (1, 2, 3)), money=(("treasury", 1600),)),
    # --- R22 missed rent and eviction ---
    S(
        "R22-h1",
        N,
        ("events:rent_missed", "events:evicted", "c1.home", "c1.missed_rent"),
        citizens=((1, 1, 0, 0),),
        edits=(("day", 6),),
        days=8,
    ),
    S(
        "R22-h2",
        A,
        ("c1",),
        citizens=((1, 1, 0, 0),),
        edits=(("day", 6), ("job", 1, 2, 3), ("c", 1, {"missed_rent": 1})),
    ),
    S(
        "R22-h3",
        N,
        ("c1.missed_rent", "c2.home", "events", "ledger:rent"),
        citizens=((1, 1, 1400, 0), (2, 1, 1399, 0)),
        edits=(("day", 13), ("c", 1, {"missed_rent": 1}), ("c", 2, {"missed_rent": 1})),
    ),
    S(
        "R22-h4",
        N,
        ("events", "ledger:rent"),
        citizens=((1, 1, 0, 0), (2, 1, 0, 0), (3, 1, 2000, 0)),
        edits=(("day", 27), ("c", 2, {"missed_rent": 1})),
    ),
    # --- R23 capacity ---
    S(
        "R23-h1",
        A,
        ("c3.job", "c4.job"),
        citizens=people(1, (1, 2, 3, 4)),
        edits=(("job", 1, 2, 0), ("job", 2, 2, 0)),
    ),
    S(
        "R23-h2",
        ("H.H.H", "#####"),
        ("c9", "events:arrived"),
        citizens=people(1, (1, 2, 3, 4)) + people(2, (5, 6, 7, 8)),
    ),
    S(
        "R23-h3",
        A,
        ("c3.job", "c4.job", "c5.job", "c6.job", "c7.job"),
        citizens=people(5, (1, 2, 3)) + people(4, (4, 5, 6, 7)),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0), ("job", 6, 2, 0), ("job", 7, 2, 0)),
    ),
    S(
        "R23-h4",
        N,
        ("c5", "events:arrived"),
        citizens=people(1, (1, 2, 3, 4)),
        edits=(("c", 1, {"status": "departed", "home": None}),),
    ),
    # --- R24 happiness ---
    S("R24-h1", W, ("c1.happiness", "c1.commute"), citizens=((1, 1, 0, 0),)),
    S(
        "R24-h2",
        ("P..H.H", "######"),
        ("c1.happiness", "c2.happiness"),
        citizens=((1, 1, 0, 0), (2, 2, 0, 0)),
    ),
    S(
        "R24-h3",
        N,
        ("c1.happiness", "c1.unhappy_days"),
        citizens=((1, 1, 0, 100),),
        edits=(("c", 1, {"home": None, "unhappy_days": 2}),),
    ),
    S(
        "R24-h4",
        N,
        ("c1.happiness", "c1.unhappy_days", "c2.happiness", "c2.unhappy_days"),
        citizens=((1, 1, 0, 0), (2, 1, 0, 2)),
        edits=(
            ("c", 1, {"home": None, "unhappy_days": 3}),
            ("c", 2, {"home": None, "unhappy_days": 3}),
        ),
    ),
    S(
        "R24-h5",
        A,
        ("c1.happiness", "c2.happiness"),
        citizens=((1, 4, 0, 0), (2, 4, 0, 0)),
        edits=(("job", 1, 3, 0), ("job", 2, 2, 0), ("b", 3, {"fire_until": 2})),
    ),
    # --- R25 determinism ---
    S(
        "R25-h1",
        A,
        ("twice_same", "hash"),
        citizens=people(1, (1, 2, 3), 2000, 30),
        money=(("shop", 3000), ("factory", 3000)),
        days=10,
        mode="twice",
    ),
    S(
        "R25-h2",
        B,
        ("twice_same", "hash"),
        citizens=people(4, (1, 2), 900, 60),
        money=(("shop", 1000),),
        seed=5,
        days=10,
        mode="twice",
    ),
    S(
        "R25-h3",
        D,
        ("twice_same", "hash"),
        citizens=people(1, (1, 2)) + people(2, (3, 4, 5)) + people(5, (6,), 4000, 0),
        money=(("shop", 2500), ("factory", 9000), ("bank", 20000), ("treasury", 6000)),
        seed=7,
        days=15,
        mode="twice",
    ),
    # --- R26 road wear ---
    S(
        "R26-h1",
        D,
        ("roads",),
        citizens=people(1, (1, 2)) + people(5, (3,)),
        money=(("shop", 5000), ("factory", 5000)),
    ),
    S(
        "R26-h2",
        A,
        ("roads", "events:road_closed"),
        citizens=people(1, (1, 2, 3)),
        road_condition=((1, 1, 1),),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0), ("job", 3, 3, 0)),
    ),
    S(
        "R26-h3",
        A,
        ("roads", "events:road_closed"),
        citizens=people(4, (1,)),
        edits=(("job", 1, 2, 0), ("road", 2, 1, 0)),
    ),
    S(
        "R26-h4",
        D,
        ("roads", "events:road_closed"),
        citizens=people(1, (1,)),
        road_condition=((1, 1, 1), (1, 4, 1), (1, 6, 1)),
        edits=(("job", 1, 4, 0),),
    ),
    # --- R27 closed roads ---
    S(
        "R27-h1",
        D,
        ("c1.commute", "ledger:wage"),
        citizens=people(1, (1,)),
        money=(("factory", 5000),),
        edits=(("job", 1, 4, 0), ("road", 1, 5, 0)),
    ),
    S(
        "R27-h2",
        A,
        ("ledger:food", "c1.hunger"),
        citizens=((1, 4, 3000, 60), (2, 1, 0, 0)),
        edits=(("job", 2, 2, 0), ("stock", 2, 50), ("road", 1, 1, 0)),
    ),
    S(
        "R27-h3",
        R,
        ("c1.commute", "events:road_closed"),
        citizens=people(1, (1,)),
        money=(("factory", 5000),),
        road_condition=((0, 1, 1),),
        edits=(("job", 1, 2, 0),),
        days=2,
    ),
    S(
        "R27-h4",
        A,
        ("ledger:wholesale",),
        citizens=people(1, (1,)),
        money=(("shop", 5000),),
        edits=(("job", 1, 2, 0), ("stock", 3, 50), ("road", 1, 2, 0)),
    ),
    # --- R28 road repair ---
    S(
        "R28-h1",
        A,
        ("roads", "events:road_repaired"),
        money=(("treasury", 5000),),
        road_condition=((1, 3, 100), (0, 3, 100)),
    ),
    S(
        "R28-h2",
        R,
        ("roads", "ledger:road_repair", "c1.commute"),
        citizens=people(1, (1,)),
        money=(("treasury", 5000),),
        edits=(("job", 1, 2, 0), ("road", 0, 1, 0)),
        days=2,
    ),
    S(
        "R28-h3",
        A,
        ("events:road_repaired",),
        money=(("treasury", 20000),),
        road_condition=((1, 0, 50), (1, 1, 60), (1, 2, 70)),
        days=2,
    ),
    S(
        "R28-h4",
        A,
        ("events:road_repaired",),
        money=(("treasury", 20000),),
        road_condition=((0, 1, 300), (1, 4, 299)),
    ),
    # --- R29 fire ---
    S(
        "R29-h1",
        A,
        ("events:fire_started", "ledger:wholesale", "b3.fire_until"),
        citizens=people(1, (1,)),
        money=(("shop", 9000),),
        edits=(("job", 1, 2, 0), ("stock", 3, 50)),
        seed=fire_seed(1, 3, (2, 3), 1),
    ),
    S(
        "R29-h2",
        A,
        ("ledger:wage", "c1.job", "c1.commute", "b2.fire_until"),
        citizens=people(1, (1,)),
        money=(("shop", 9000),),
        edits=(("job", 1, 2, 0),),
        seed=fire_seed(1, 2, (2, 3), 1),
    ),
    S(
        "R29-h3",
        A,
        ("events:fire_started", "events:fire_ended"),
        seed=fire_seed(1, 3, (2, 3), 6),
        days=6,
    ),
    S(
        "R29-h4",
        A,
        ("ledger:loan_principal", "b3.cash"),
        money=(("factory", 5000), ("bank", 1000)),
        edits=(("b", 3, {"fire_until": 5}), ("loan", 3, 4000, 4000, 1, 0)),
    ),
    S(
        "R29-h5",
        D2,
        ("ledger:food",),
        citizens=((1, 2, 5000, 60), (2, 2, 0, 0), (3, 2, 0, 0)),
        edits=(
            ("job", 2, 1, 0),
            ("job", 3, 3, 0),
            ("stock", 1, 40),
            ("stock", 3, 40),
            ("b", 1, {"fire_until": 2}),
        ),
    ),
    # --- R30 revenue window ---
    S(
        "R30-h1",
        A,
        ("b3.revenue", "b2.revenue"),
        citizens=people(1, (1,)),
        money=(("shop", 9000),),
        edits=(("job", 1, 2, 0), ("stock", 3, 50)),
    ),
    S(
        "R30-h2",
        D,
        ("b3.revenue",),
        citizens=((1, 2, 30000, 60), (2, 2, 30000, 0)),
        money=(("shop", 9000),),
        edits=(("job", 2, 3, 0), ("stock", 3, 60)),
        days=8,
    ),
    S(
        "R30-h3",
        A,
        ("b2.revenue", "b3.revenue"),
        money=(("shop", 3000),),
        edits=(("stock", 3, 20), ("b", 3, {"broke_days": 13, "revenue": [9, 9, 9, 9, 9, 9, 9]})),
    ),
    S(
        "R30-h4",
        A,
        ("b3.revenue", "ledger:loan"),
        citizens=people(5, (1,)),
        money=(("factory", 100), ("bank", 50000)),
        edits=(("job", 1, 3, 0), ("b", 3, {"revenue": [500, 0, 0, 0, 0, 0, 0]})),
    ),
    # --- R31 borrowing ---
    S(
        "R31-h1",
        A,
        ("ledger:loan", "b3.loan"),
        citizens=people(5, (1,)),
        money=(("factory", 10), ("bank", 2500)),
        edits=(("job", 1, 3, 0), ("b", 3, {"revenue": [0, 0, 0, 0, 0, 500, 500]})),
    ),
    S(
        "R31-h2",
        A,
        ("ledger:loan",),
        citizens=people(5, (1, 2)),
        money=(("factory", 2000), ("bank", 50000)),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0), ("b", 3, {"revenue": [1000] * 7})),
    ),
    S(
        "R31-h3",
        A,
        ("ledger:loan", "events:loan_issued"),
        citizens=((1, 5, 0, 0), (2, 1, 0, 0)),
        money=(("factory", 1500), ("bank", 50000)),
        edits=(
            ("job", 1, 3, 0),
            ("job", 2, 3, 0),
            ("road", 1, 1, 0),
            ("b", 3, {"revenue": [100] * 7}),
        ),
    ),
    S(
        "R31-h4",
        A,
        ("events", "b3.loan", "ledger:loan"),
        citizens=people(5, (1,)),
        money=(("factory", 700), ("bank", 50000)),
        edits=(
            ("job", 1, 3, 0),
            ("loan", 3, 2000, 500, 1, 0),
            ("b", 3, {"revenue": [0] * 6 + [1000]}),
        ),
    ),
    S(
        "R31-h5",
        A,
        ("b3.loan",),
        citizens=people(5, (1,)),
        money=(("bank", 50000),),
        edits=(("job", 1, 3, 0), ("b", 3, {"revenue": [0] * 5 + [1000, 1]})),
    ),
    # --- R32 loan payments ---
    S(
        "R32-h1",
        A,
        ("ledger", "events:loan_repaid", "b3.loan"),
        money=(("factory", 5000),),
        edits=(("loan", 3, 4000, 99, 1, 0),),
    ),
    S(
        "R32-h2",
        A,
        ("ledger", "b3.loan"),
        money=(("factory", 5000),),
        edits=(("loan", 3, 4000, 4000, 2, 0),),
    ),
    S(
        "R32-h3",
        A,
        ("ledger:loan_principal", "ledger:loan_interest", "b3.cash"),
        money=(("factory", 1040),),
        edits=(("loan", 3, 4000, 4000, 1, 0),),
    ),
    S(
        "R32-h4",
        A,
        ("ledger:loan_principal", "ledger:loan_interest", "b3.loan"),
        money=(("factory", 10000),),
        edits=(("loan", 3, 4000, 4000, 1, 0),),
        days=15,
    ),
    # --- R33 missed payments and default ---
    S(
        "R33-h1",
        A,
        ("b3.loan", "ledger"),
        money=(("factory", 5000),),
        edits=(("loan", 3, 4000, 4000, 1, 1),),
    ),
    S(
        "R33-h2",
        A,
        ("ledger:loan_seizure", "events:loan_default", "b3.credit"),
        edits=(("loan", 3, 4000, 3000, 1, 1),),
    ),
    S(
        "R33-h3",
        A,
        ("ledger:loan_seizure", "events:loan_default", "b3.cash"),
        money=(("factory", 805),),
        edits=(("loan", 3, 4000, 800, 1, 1),),
    ),
    S(
        "R33-h4",
        A,
        ("ledger:loan", "b3.credit", "b3.loan"),
        citizens=people(5, (1,)),
        money=(("factory", 100), ("bank", 50000)),
        edits=(("job", 1, 3, 0), ("loan", 3, 4000, 4000, 1, 1), ("b", 3, {"revenue": [5000] * 7})),
    ),
    S(
        "R33-h5",
        A,
        ("events:loan_payment_missed", "b3.loan"),
        money=(("factory", 100),),
        edits=(("loan", 3, 4000, 4000, 1, 0),),
        days=8,
    ),
    # --- R34 the bank's books ---
    S(
        "R34-h1",
        A,
        ("bank",),
        citizens=people(1, (1,)),
        money=(("factory", 5000), ("shop", 10), ("bank", 30000)),
        edits=(("job", 1, 2, 0), ("loan", 3, 4000, 4000, 1, 0), ("b", 2, {"revenue": [700] * 7})),
    ),
    S(
        "R34-h2",
        A,
        ("bank",),
        money=(("factory", 50), ("bank", 1000)),
        edits=(("loan", 3, 4000, 3000, 1, 1),),
    ),
    S(
        "R34-h3",
        A,
        ("bank", "b2.loan", "b3.loan"),
        citizens=people(1, (1, 2)) + people(5, (3, 4)),
        money=(("shop", 1000), ("factory", 1000), ("bank", 40000)),
        edits=(("b", 2, {"revenue": [400] * 7}), ("b", 3, {"revenue": [300] * 7})),
        days=10,
    ),
    # --- R35 bankruptcy ---
    S(
        "R35-h1",
        A,
        ("b3.status", "events:bankrupt"),
        edits=(("b", 3, {"broke_days": 13, "fire_until": 5}),),
    ),
    S(
        "R35-h2",
        A,
        ("b2.status", "b2.broke_days", "b3.broke_days"),
        edits=(("b", 2, {"broke_days": 13}),),
    ),
    S("R35-h3", A, ("events:bankrupt",), edits=(("b", 3, {"broke_days": 10}),), days=4),
    S(
        "R35-h4",
        A,
        ("b3.status", "ledger:wage"),
        citizens=people(5, (1,)),
        money=(("factory", 1000),),
        edits=(("job", 1, 3, 0), ("b", 3, {"broke_days": 13})),
    ),
    # --- R36 liquidation ---
    S(
        "R36-h1",
        D2,
        ("ledger:liquidation_sale", "b1.stock", "b3.stock", "b4.lost"),
        money=(("shop", 1000),),
        edits=(("stock", 4, 30), ("b", 4, {"broke_days": 13})),
    ),
    S(
        "R36-h2",
        D2,
        ("ledger:liquidation_sale", "b1.stock", "b4.lost"),
        money=(("shop", 1000),),
        edits=(("stock", 4, 30), ("b", 4, {"broke_days": 13}), ("b", 3, {"fire_until": 1})),
    ),
    S("R36-h3", ("H#F",), ("b2", "tiles"), edits=(("stock", 2, 30), ("b", 2, {"broke_days": 13}))),
    S(
        "R36-h4",
        A,
        ("c1.job", "c2.job", "tiles", "ledger:liquidation", "events"),
        citizens=people(5, (1, 2)),
        edits=(("job", 1, 3, 0), ("job", 2, 3, 0), ("b", 3, {"broke_days": 13})),
    ),
    S(
        "R36-h5",
        Q,
        ("ledger:liquidation_sale", "ledger:liquidation", "b1", "b2.stock"),
        money=(("shop", 2000),),
        edits=(("stock", 1, 10), ("b", 1, {"broke_days": 13})),
        business_cash=((0, 0, 0),),
        days=3,
    ),
    # --- R37 departures ---
    S(
        "R37-h1",
        W,
        ("c1", "events:departed"),
        citizens=((1, 1, 100, 100),),
        edits=(("job", 1, 2, 0), ("c", 1, {"unhappy_days": 6})),
    ),
    S(
        "R37-h2",
        N,
        ("events:departed", "ledger:departure"),
        citizens=((1, 1, 300, 100), (2, 1, 0, 100), (3, 1, 50, 0)),
        edits=tuple(("c", i, {"home": None, "unhappy_days": 6}) for i in (1, 2, 3)),
    ),
    S(
        "R37-h3",
        N,
        ("c1",),
        citizens=((1, 1, 300, 100),),
        edits=(("c", 1, {"home": None, "unhappy_days": 6}),),
        days=3,
    ),
    S(
        "R37-h4",
        N,
        ("events:departed",),
        citizens=((1, 1, 300, 100),),
        edits=(("c", 1, {"home": None}),),
        days=8,
    ),
    # --- R38 arrivals ---
    S(
        "R38-h1",
        N,
        ("events:arrived", "ledger:arrival", "c3"),
        citizens=((1, 1, 0, 4), (2, 1, 0, 2)),
    ),
    S("R38-h2", N, ("events:arrived",), citizens=((1, 1, 0, 6), (2, 1, 0, 4))),
    S("R38-h3", N, ("events:arrived",), citizens=people(1, (1, 2, 3, 4))),
    S(
        "R38-h4",
        ("H#H",),
        ("c10", "ledger:arrival", "next_ids"),
        citizens=((5, 1, 0, 0), (9, 1, 0, 0)),
        seed=11,
    ),
    S("R38-h5", ("H.H.H", "#####"), ("events:arrived",), citizens=people(1, (1,)), days=3),
    # --- R39 building homes ---
    S(
        "R39-h1",
        (".H#", "..."),
        ("tiles", "homes", "events:home_built", "next_ids"),
        citizens=people(1, (1, 2, 3, 4)),
        money=(("treasury", 60000),),
    ),
    S(
        "R39-h2",
        (".H#P",),
        ("ledger:build_home", "treasury"),
        citizens=people(1, (1, 2, 3, 4)),
        money=(("treasury", 60000),),
    ),
    S(
        "R39-h3",
        ("H#.",),
        ("ledger:build_home", "treasury"),
        citizens=people(1, (1, 2, 3, 4)),
        money=(("treasury", 53199),),
    ),
    S(
        "R39-h4",
        ("H#.", "..."),
        ("homes", "c5", "next_ids"),
        citizens=people(1, (1, 2, 3, 4)),
        money=(("treasury", 60000),),
        days=2,
    ),
    S(
        "R39-h5",
        ("HHHHH", "#####", "....."),
        ("ledger:build_home",),
        citizens=tuple((i, (i - 1) // 4 + 1, 0, 60) for i in range(1, 20)),
        money=(("treasury", 100000),),
    ),
    S(
        "R39-h6",
        ("HHHHH", "#####", "....."),
        ("ledger:build_home", "homes"),
        citizens=tuple((i, (i - 1) // 4 + 1, 0, 60) for i in range(1, 21)),
        money=(("treasury", 100000),),
    ),
    # --- R40 treasury order ---
    S(
        "R40-h1",
        ("H#.",),
        ("events",),
        citizens=people(1, (1, 2, 3, 4), 0, 60),
        money=(("treasury", 58200),),
        road_condition=((0, 1, 100),),
    ),
    S(
        "R40-h2",
        ("H#.",),
        ("events", "treasury"),
        citizens=people(1, (1, 2, 3, 4), 0, 60),
        money=(("treasury", 58199),),
        road_condition=((0, 1, 100),),
    ),
    S(
        "R40-h3",
        N,
        ("ledger",),
        citizens=people(1, (1, 2)),
        money=(("treasury", 5900),),
        road_condition=((0, 1, 5),),
    ),
    # --- R41 save and load ---
    S(
        "R41-h1",
        A,
        ("save_is_hash", "hash"),
        citizens=people(1, (1, 2, 3), 2000, 30),
        money=(("shop", 3000), ("factory", 3000)),
        days=6,
        mode="resume",
        resume_at=3,
    ),
    S(
        "R41-h2",
        B,
        ("save_is_hash", "hash"),
        citizens=people(1, (1, 2, 3), 1500, 45),
        money=(("shop", 1100), ("factory", 2000), ("bank", 50000)),
        days=10,
        mode="resume",
        resume_at=5,
    ),
    S(
        "R41-h3",
        D,
        ("save_is_hash", "hash"),
        citizens=people(2, (1, 2)),
        days=4,
        mode="resume",
        resume_at=0,
    ),
    S(
        "R41-h4",
        A,
        ("save_is_hash", "state"),
        citizens=people(5, (1,)),
        money=(("factory", 5000),),
        edits=(("job", 1, 3, 0), ("loan", 3, 4000, 4000, 7, 0), ("b", 2, {"fire_until": 9})),
        days=14,
        mode="resume",
        resume_at=7,
    ),
    # --- R42 resume equivalence ---
    S(
        "R42-h1",
        A,
        ("hash", "ledger"),
        citizens=people(1, (1, 2, 3), 2000, 30),
        money=(("shop", 3000), ("factory", 3000)),
        days=12,
        mode="resume",
        resume_at=6,
    ),
    S(
        "R42-h2",
        D,
        ("hash", "events"),
        citizens=people(1, (1, 2)) + people(2, (3, 4, 5)),
        money=(("shop", 2500), ("factory", 9000), ("bank", 20000)),
        seed=3,
        days=15,
        mode="resume",
        resume_at=8,
    ),
    S(
        "R42-h3",
        B,
        ("hash", "state"),
        citizens=people(4, (1, 2), 900, 60),
        money=(("shop", 1000),),
        seed=9,
        days=9,
        mode="resume",
        resume_at=1,
    ),
]


def all_scenarios() -> list[Scenario]:
    """Stage 1 scenarios, then those of every change request (scenarios_cr<k>.py)."""
    import importlib

    found = list(SCENARIOS)
    for cr in range(1, 6):
        found += importlib.import_module(f"scenarios_cr{cr}").SCENARIOS
    return found
