import sys, json
sys.path.insert(0, ".")
from city import City, check_invariants, draw, FIRE_ODDS
seed = int(sys.argv[1]) if len(sys.argv) > 1 else 42
days = int(sys.argv[2]) if len(sys.argv) > 2 else 3
c = City.from_files("ex/map.json", "ex/citizens.json", seed)
check_invariants(c)
print("day0", c.state_hash())
n = 0
for d in range(1, days + 1):
    c.step()
    check_invariants(c)
    print("== day", d, c.state_hash())
    for e in c.led[n:]:
        print("  ", e["from"], "->", e["to"], e["amount"], e["reason"])
    n = len(c.led)
    for e in c.evs:
        if e["day"] == d: print("   EV", {k: v for k, v in e.items() if v is not None})
    print("   fire draws", {b: draw(seed, d, "fire", b) % FIRE_ODDS for b in (3, 5, 7)})
    s = c.s
    print("   biz", [(b["id"], b["cash"], b["stock"], b["price"]) for b in s["businesses"]])
    print("   cit", [(x["id"], x["cash"], x["hunger"], x["happiness"], x["commute"], x["job"]) for x in s["citizens"]])
    print("   roads<1000", [(r["row"], r["col"], r["condition"]) for r in s["roads"] if r["condition"] < 1000])
    print("   treasury", s["treasury"], s["bank"], s["outside"])
