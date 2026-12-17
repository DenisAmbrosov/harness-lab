import sys, collections
sys.path.insert(0, ".")
from stats import run
want = ["loan_issued", "road_closed", "evicted", "bankrupt", "departed", "fire_started", "arrived", "home_built", "loan_default", "loan_repaid"]
for seed in [1, 2, 3, 7, 42, 100, 2026, 31337]:
    c, first = run(seed, int(sys.argv[1]), verbose=False)
    act = [x for x in c.s["citizens"] if x["status"] == "active"]
    print(seed, {k: first.get(k) for k in want}, "pop", len(act), "biz", sum(1 for b in c.s["businesses"] if b["status"] == "active"), "n30", {k: sum(1 for e in c.evs if e["type"] == k and e["day"] <= 30) for k in ["evicted", "bankrupt", "departed", "road_closed", "loan_issued", "arrived"]})
