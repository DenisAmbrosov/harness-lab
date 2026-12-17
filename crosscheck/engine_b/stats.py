import sys, json, collections
sys.path.insert(0, ".")
import city as E
from city import City, check_invariants
def run(seed, days, verbose=True, mp="main/map.json", cz="main/citizens.json"):
    c = City.from_files(mp, cz, seed)
    first = {}
    for d in range(1, days + 1):
        c.step(); check_invariants(c)
        s = c.s
        act = [x for x in s["citizens"] if x["status"] == "active"]
        for e in c.evs:
            if e["day"] == d: first.setdefault(e["type"], d)
        if verbose and (d <= 5 or d % 5 == 0):
            cnt = collections.Counter(e["type"] for e in c.evs if e["day"] == d)
            print(d, "pop", len(act), "emp", sum(1 for x in act if x["job"]), "homeless", sum(1 for x in act if x["home"] is None),
                  "biz", sum(1 for b in s["businesses"] if b["status"] == "active"), "treas", s["treasury"]["cash"],
                  "hap", sum(x["happiness"] for x in act) // max(1, len(act)), "closed", sum(1 for r in s["roads"] if r["condition"] == 0),
                  "loans", sum(1 for b in s["businesses"] if b["loan"]), dict(cnt))
    return c, first
if __name__ == "__main__":
    seed = int(sys.argv[1]); days = int(sys.argv[2])
    c, first = run(seed, days)
    print("FIRST", first)
    tot = collections.Counter(e["type"] for e in c.evs)
    print("TOTAL", dict(tot))
    print("biz", [(b["id"], b["type"][0], b["status"][0], b["cash"], b["stock"], b["price"], b["broke_days"], bool(b["loan"]), b["credit"][0]) for b in c.s["businesses"]])
