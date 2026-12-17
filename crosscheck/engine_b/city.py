"""Scratch engine used only to check the spec examples and tune the maps.

Not the reference engine. Written from spec/CITY.md, stdlib only.
"""
import copy
import hashlib
import json
from collections import deque

WAGE = 1000
INCOME_TAX_PCT = 10
SALES_TAX_PCT = 5
RENT = 1400
RENT_PERIOD = 7
EVICT_AFTER_MISSES = 2
BENEFIT = 800
WHOLESALE_PRICE = 500
LIQUIDATION_PRICE = 250
PRICE_START = 900
PRICE_MIN = 700
PRICE_MAX = 1000
PRICE_STEP_PCT = 5
LOW_STOCK = 20
HIGH_STOCK = 100
RESTOCK_BELOW = 30
SHOP_TARGET = 80
SPOIL_PCT = 2
HUNGER_PER_DAY = 20
HUNGRY_ABOVE = 40
MEAL_RELIEF = 30
HUNGER_MAX = 100
UNITS_PER_WORKER = 3
MIN_FACTORY_WORKERS = 2
FACTORY_STOCK_MAX = 200
SHOP_JOBS = 2
FACTORY_JOBS = 6
HOME_CAPACITY = 4
ROAD_MAX = 1000
REPAIR_BELOW = 300
REPAIR_COST = 5000
HOME_COST = 50000
BUILD_BELOW_PCT = 5
FIRE_ODDS = 120
FIRE_DAYS = 5
LOAN_MULTIPLE = 3
LOAN_MIN = 1000
LOAN_TERM = 4
LOAN_PERIOD = 7
INTEREST_PCT = 1
LOAN_DEFAULT_MISSES = 2
BANKRUPT_AFTER = 14
HAPPY_BASE = 80
COMMUTE_CAP = 20
HOMELESS_PENALTY = 50
PARK_BONUS = 10
PARK_RADIUS = 3
UNHAPPY_BELOW = 20
DEPART_AFTER = 7
ARRIVAL_HAPPINESS = 68
ARRIVAL_CASH_MIN = 10000
ARRIVAL_CASH_MAX = 20000
REVENUE_DAYS = 7
CASH_CAP = 60000

NESW = ((-1, 0), (0, 1), (1, 0), (0, -1))


def draw(seed, day, kind, ident):
    text = f"{seed}:{day}:{kind}:{ident}"
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest(), 16)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


class City:
    def __init__(self):
        self.s = None  # the state dict, exactly what state() returns
        self.led = []
        self.evs = []

    # ---------- construction ----------
    @classmethod
    def from_files(cls, map_path, citizens_path, seed):
        with open(map_path) as f:
            m = json.load(f)
        with open(citizens_path) as f:
            cz = json.load(f)
        self = cls()
        rows, cols = m["rows"], m["cols"]
        tiles = list(m["tiles"])
        cash_over = {(o["row"], o["col"]): o["cash"] for o in m.get("business_cash", [])}
        cond_over = {(o["row"], o["col"]): o["condition"] for o in m.get("road_condition", [])}
        roads, homes, businesses = [], [], []
        nid = 1
        for r in range(rows):
            for c in range(cols):
                ch = tiles[r][c]
                if ch == "#":
                    roads.append({"row": r, "col": c, "condition": cond_over.get((r, c), ROAD_MAX)})
                elif ch == "H":
                    homes.append({"id": nid, "row": r, "col": c})
                    nid += 1
                elif ch in "SF":
                    typ = "shop" if ch == "S" else "factory"
                    default = m["shop_cash"] if ch == "S" else m["factory_cash"]
                    businesses.append({
                        "id": nid, "type": typ, "row": r, "col": c, "status": "active",
                        "cash": cash_over.get((r, c), default), "stock": 0,
                        "price": PRICE_START if ch == "S" else None,
                        "fire_until": 0, "broke_days": 0, "credit": "good",
                        "produced": 0, "bought": 0, "sold": 0, "lost": 0,
                        "revenue": [0] * REVENUE_DAYS, "loan": None,
                    })
                    nid += 1
        citizens = []
        for c in sorted(cz["citizens"], key=lambda x: x["id"]):
            citizens.append({
                "id": c["id"], "status": "active", "home": c["home"], "job": None,
                "hired_day": None, "cash": c["cash"], "hunger": c["hunger"],
                "happiness": 0, "commute": None, "missed_rent": 0, "unhappy_days": 0,
            })
        self.s = {
            "day": 0, "seed": seed, "rows": rows, "cols": cols, "tiles": tiles,
            "roads": roads, "homes": homes, "businesses": businesses, "citizens": citizens,
            "treasury": {"cash": 0}, "bank": {"cash": 0, "receivable": 0},
            "outside": {"cash": 0},
            "next_building_id": nid,
            "next_citizen_id": (max(c["id"] for c in citizens) + 1) if citizens else 1,
        }
        self._index()
        # opening balances: every account starts at 0 and is funded from outside
        opening = [("treasury", m["treasury_cash"]), ("bank", m["bank_cash"])]
        for b in businesses:
            opening.append((f"b{b['id']}", b["cash"]))
            b["cash"] = 0
        for c in citizens:
            opening.append((f"c{c['id']}", c["cash"]))
            c["cash"] = 0
        for acct, amount in opening:
            self._pay("outside", acct, amount, "opening")
        for c in citizens:
            c["happiness"] = self._happiness(c)
        return self

    @classmethod
    def from_parts(cls, state, ledger, events):
        self = cls()
        self.s = copy.deepcopy(state)
        self.led = copy.deepcopy(ledger)
        self.evs = copy.deepcopy(events)
        self._index()
        return self

    def save(self, path):
        with open(path, "wb") as f:
            f.write(canonical({"state": self.s, "ledger": self.led, "events": self.evs}).encode("utf-8"))

    @classmethod
    def load(cls, path):
        with open(path) as f:
            d = json.load(f)
        return cls.from_parts(d["state"], d["ledger"], d["events"])

    def _index(self):
        s = self.s
        self.grid = [list(row) for row in s["tiles"]]
        self.road = {(r["row"], r["col"]): r for r in s["roads"]}
        self.home = {h["id"]: h for h in s["homes"]}
        self.biz = {b["id"]: b for b in s["businesses"]}
        self.cit = {c["id"]: c for c in s["citizens"]}
        self._bfs_cache = {}

    # ---------- public ----------
    def state(self):
        return copy.deepcopy(self.s)

    def ledger(self):
        return copy.deepcopy(self.led)

    def events(self):
        return copy.deepcopy(self.evs)

    def state_hash(self):
        obj = {"state": self.s, "ledger": self.led, "events": self.evs}
        return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()

    def step(self, days=1):
        for _ in range(days):
            self._day()

    # ---------- helpers ----------
    def _acct(self, name):
        if name in ("outside", "treasury", "bank"):
            return self.s[name]
        if name[0] == "b":
            return self.biz[int(name[1:])]
        return self.cit[int(name[1:])]

    def _pay(self, src, dst, amount, reason):
        if amount <= 0:
            return
        a, b = self._acct(src), self._acct(dst)
        a["cash"] -= amount
        b["cash"] += amount
        assert src == "outside" or a["cash"] >= 0, (src, dst, amount, reason)
        self.led.append({"day": self.s["day"], "from": src, "to": dst, "amount": amount, "reason": reason})
        if reason in ("food", "wholesale"):
            self.rev_today[int(dst[1:])] = self.rev_today.get(int(dst[1:]), 0) + amount

    def _event(self, typ, citizen=None, building=None, row=None, col=None, amount=None):
        self.evs.append({"day": self.s["day"], "type": typ, "citizen": citizen,
                         "building": building, "row": row, "col": col, "amount": amount})

    def _open(self, pos):
        r = self.road.get(pos)
        return r is not None and r["condition"] > 0

    def _entrance(self, pos):
        best = None
        for dr, dc in NESW:
            p = (pos[0] + dr, pos[1] + dc)
            if self._open(p) and (best is None or p < best):
                best = p
        return best

    def _bfs(self, src):
        if src in self._bfs_cache:
            return self._bfs_cache[src]
        dist, parent = {src: 0}, {src: None}
        q = deque([src])
        while q:
            cur = q.popleft()
            for dr, dc in NESW:
                p = (cur[0] + dr, cur[1] + dc)
                if p not in dist and self._open(p):
                    dist[p] = dist[cur] + 1
                    parent[p] = cur
                    q.append(p)
        self._bfs_cache[src] = (dist, parent)
        return dist, parent

    def _pos(self, building_id):
        b = self.home.get(building_id) or self.biz.get(building_id)
        return (b["row"], b["col"])

    def _path(self, a_id, b_id):
        """(length, tiles) from entrance of a to entrance of b, or None."""
        ea, eb = self._entrance(self._pos(a_id)), self._entrance(self._pos(b_id))
        if ea is None or eb is None:
            return None
        dist, parent = self._bfs(ea)
        if eb not in dist:
            return None
        tiles, cur = [], eb
        while cur is not None:
            tiles.append(cur)
            cur = parent[cur]
        tiles.reverse()
        return dist[eb], tiles

    def _nearest(self, a_id, candidate_ids):
        best = None
        for bid in sorted(candidate_ids):
            p = self._path(a_id, bid)
            if p is not None and (best is None or p[0] < best[0]):
                best = (p[0], bid, p[1])
        return best  # (length, id, tiles) or None

    def _burning(self, b):
        return b["fire_until"] >= self.s["day"]

    def _workers(self, bid):
        return [c for c in self.s["citizens"] if c["status"] == "active" and c["job"] == bid]

    def _residents(self, hid):
        return sum(1 for c in self.s["citizens"] if c["status"] == "active" and c["home"] == hid)

    def _trip(self, tiles):
        for t in tiles:
            self.trips[t] = self.trips.get(t, 0) + 1

    def _happiness(self, c):
        h = HAPPY_BASE - c["hunger"] // 2
        if c["commute"] is not None:
            h -= min(c["commute"], COMMUTE_CAP)
        if c["home"] is None:
            h -= HOMELESS_PENALTY
        else:
            hr, hc = self._pos(c["home"])
            near = any(self.grid[r][k] == "P" and abs(r - hr) + abs(k - hc) <= PARK_RADIUS
                       for r in range(self.s["rows"]) for k in range(self.s["cols"]))
            if near:
                h += PARK_BONUS
        return max(0, min(100, h))

    def _set_tile(self, r, c, ch):
        self.grid[r][c] = ch
        self.s["tiles"][r] = "".join(self.grid[r])

    # ---------- one day ----------
    def _day(self):
        s = self.s
        s["day"] += 1
        day = s["day"]
        self._bfs_cache = {}
        self.trips = {}
        self.rev_today = {}
        present = {}  # business id -> list of present workers
        active_c = lambda: [c for c in s["citizens"] if c["status"] == "active"]
        active_b = lambda: [b for b in s["businesses"] if b["status"] == "active"]

        # 1 fire
        for b in active_b():
            if b["fire_until"] > 0 and b["fire_until"] == day - 1:
                self._event("fire_ended", building=b["id"])
            if b["fire_until"] < day and draw(s["seed"], day, "fire", b["id"]) % FIRE_ODDS == 0:
                b["fire_until"] = day + FIRE_DAYS - 1
                self._event("fire_started", building=b["id"])

        # 2 hunger
        for c in active_c():
            c["hunger"] = min(HUNGER_MAX, c["hunger"] + HUNGER_PER_DAY)

        # 3 jobs
        count = {b["id"]: len(self._workers(b["id"])) for b in active_b()}
        cap = lambda b: SHOP_JOBS if b["type"] == "shop" else FACTORY_JOBS
        for c in active_c():
            if c["home"] is None or c["job"] is not None:
                continue
            cands = [b["id"] for b in active_b() if not self._burning(b) and count[b["id"]] < cap(b)]
            best = self._nearest(c["home"], cands)
            if best:
                c["job"], c["hired_day"] = best[1], day
                count[best[1]] += 1
                self._event("hired", citizen=c["id"], building=best[1])

        # 4 attendance
        for b in active_b():
            present[b["id"]] = []
        for c in active_c():
            c["commute"] = None
            if c["job"] is None:
                continue
            b = self.biz[c["job"]]
            if self._burning(b):
                continue
            p = self._path(c["home"], b["id"])
            if p is None:
                continue
            c["commute"] = p[0]
            self._trip(p[1])
            present[b["id"]].append(c)

        # 5 loans: payments, then new loans
        for b in active_b():
            ln = b["loan"]
            if ln is None or ln["next_due"] != day:
                continue
            interest = ln["outstanding"] * INTEREST_PCT // 100
            part = min(ln["installment"], ln["outstanding"])
            due = part + interest
            name = f"b{b['id']}"
            if b["cash"] >= due:
                self._pay(name, "bank", part, "loan_principal")
                self._pay(name, "bank", interest, "loan_interest")
                ln["outstanding"] -= part
                if ln["outstanding"] == 0:
                    b["loan"] = None
                    self._event("loan_repaid", building=b["id"])
                else:
                    ln["next_due"] += LOAN_PERIOD
            else:
                ln["missed"] += 1
                self._event("loan_payment_missed", building=b["id"], amount=due)
                if ln["missed"] >= LOAN_DEFAULT_MISSES:
                    self._close_loan(b)
                else:
                    ln["next_due"] += LOAN_PERIOD
        for b in active_b():
            if b["loan"] is not None or b["credit"] != "good":
                continue
            if b["cash"] >= WAGE * count[b["id"]]:
                continue
            amount = min(LOAN_MULTIPLE * sum(b["revenue"]), s["bank"]["cash"])
            if amount < LOAN_MIN:
                continue
            self._pay("bank", f"b{b['id']}", amount, "loan")
            b["loan"] = {"principal": amount, "outstanding": amount,
                         "installment": (amount + LOAN_TERM - 1) // LOAN_TERM,
                         "next_due": day + LOAN_PERIOD, "missed": 0}
            self._event("loan_issued", building=b["id"], amount=amount)

        # 6 production
        for b in active_b():
            if b["type"] != "factory":
                continue
            n = len(present[b["id"]])
            if n >= MIN_FACTORY_WORKERS:
                q = min(n * UNITS_PER_WORKER, FACTORY_STOCK_MAX - b["stock"])
                b["stock"] += q
                b["produced"] += q

        # 7 prices
        for b in active_b():
            if b["type"] != "shop":
                continue
            if b["stock"] < LOW_STOCK:
                b["price"] = min(PRICE_MAX, b["price"] * (100 + PRICE_STEP_PCT) // 100)
            elif b["stock"] > HIGH_STOCK:
                b["price"] = max(PRICE_MIN, b["price"] * (100 - PRICE_STEP_PCT) // 100)

        # 8 wholesale
        is_open = lambda b: b["status"] == "active" and not self._burning(b) and len(present[b["id"]]) >= 1
        for b in active_b():
            if b["type"] != "shop" or not is_open(b) or b["stock"] >= RESTOCK_BELOW:
                continue
            cands = [f["id"] for f in active_b()
                     if f["type"] == "factory" and not self._burning(f) and f["stock"] >= 1]
            best = self._nearest(b["id"], cands)
            if not best:
                continue
            f = self.biz[best[1]]
            qty = min(SHOP_TARGET - b["stock"], f["stock"], b["cash"] // WHOLESALE_PRICE)
            if qty >= 1:
                self._pay(f"b{b['id']}", f"b{f['id']}", qty * WHOLESALE_PRICE, "wholesale")
                f["stock"] -= qty
                f["sold"] += qty
                b["stock"] += qty
                b["bought"] += qty

        # 9 retail
        for c in active_c():
            if c["home"] is None or c["hunger"] <= HUNGRY_ABOVE:
                continue
            cands = [b["id"] for b in active_b() if b["type"] == "shop" and is_open(b) and b["stock"] >= 1]
            best = self._nearest(c["home"], cands)
            if not best:
                continue
            b = self.biz[best[1]]
            price = b["price"]
            if c["cash"] < price:
                continue
            tax = price * SALES_TAX_PCT // 100
            self._pay(f"c{c['id']}", f"b{b['id']}", price - tax, "food")
            self._pay(f"c{c['id']}", "treasury", tax, "sales_tax")
            c["hunger"] = max(0, c["hunger"] - MEAL_RELIEF)
            b["stock"] -= 1
            b["sold"] += 1
            self._trip(best[2])

        # 10 wages
        for b in active_b():
            unpaid = 0
            for c in sorted(present[b["id"]], key=lambda c: (c["hired_day"], c["id"])):
                gross = min(WAGE, b["cash"])
                tax = gross * INCOME_TAX_PCT // 100
                self._pay(f"b{b['id']}", f"c{c['id']}", gross - tax, "wage")
                self._pay(f"b{b['id']}", "treasury", tax, "income_tax")
                unpaid += WAGE - gross
            if unpaid > 0:
                self._event("wages_short", building=b["id"], amount=unpaid)

        # 10b profit tax
        for b in active_b():
            if b["cash"] > CASH_CAP:
                self._pay(f"b{b['id']}", "treasury", b["cash"] - CASH_CAP, "profit_tax")

        # 11 benefits
        for c in active_c():
            if c["home"] is not None and c["job"] is None and s["treasury"]["cash"] >= BENEFIT:
                self._pay("treasury", f"c{c['id']}", BENEFIT, "benefit")

        # 12 rent
        if day % RENT_PERIOD == 0:
            for c in active_c():
                if c["home"] is None:
                    continue
                if c["cash"] >= RENT:
                    self._pay(f"c{c['id']}", "treasury", RENT, "rent")
                    c["missed_rent"] = 0
                else:
                    c["missed_rent"] += 1
                    self._event("rent_missed", citizen=c["id"], building=c["home"])
                    if c["missed_rent"] >= EVICT_AFTER_MISSES:
                        self._event("evicted", citizen=c["id"], building=c["home"])
                        c["home"], c["job"], c["hired_day"], c["missed_rent"] = None, None, None, 0

        # 13 spoilage
        for b in active_b():
            if b["type"] == "shop":
                lost = (b["stock"] * SPOIL_PCT + 99) // 100
                b["stock"] -= lost
                b["lost"] += lost

        # 14 bankruptcy
        for b in active_b():
            b["broke_days"] = b["broke_days"] + 1 if b["cash"] == 0 else 0
            if b["broke_days"] >= BANKRUPT_AFTER:
                self._liquidate(b)

        # 15 roads: wear, then one repair
        for r in s["roads"]:
            n = self.trips.get((r["row"], r["col"]), 0)
            if n and r["condition"] > 0:
                r["condition"] = max(0, r["condition"] - n)
                if r["condition"] == 0:
                    self._event("road_closed", row=r["row"], col=r["col"])
        cands = [r for r in s["roads"] if r["condition"] < REPAIR_BELOW]
        if cands and s["treasury"]["cash"] >= REPAIR_COST:
            r = min(cands, key=lambda r: (r["condition"], r["row"], r["col"]))
            self._pay("treasury", "outside", REPAIR_COST, "road_repair")
            r["condition"] = ROAD_MAX
            self._event("road_repaired", row=r["row"], col=r["col"], amount=REPAIR_COST)
        self._bfs_cache = {}

        # 16 build a home
        total = HOME_CAPACITY * len(s["homes"])
        housed = sum(1 for c in active_c() if c["home"] is not None)
        if (total - housed) * 100 < BUILD_BELOW_PCT * total and s["treasury"]["cash"] >= HOME_COST:
            site = None
            for r in range(s["rows"]):
                for c in range(s["cols"]):
                    if self.grid[r][c] == "." and self._entrance((r, c)) is not None:
                        site = (r, c)
                        break
                if site:
                    break
            if site:
                self._pay("treasury", "outside", HOME_COST, "build_home")
                hid = s["next_building_id"]
                s["next_building_id"] += 1
                h = {"id": hid, "row": site[0], "col": site[1]}
                s["homes"].append(h)
                self.home[hid] = h
                self._set_tile(site[0], site[1], "H")
                self._event("home_built", building=hid, row=site[0], col=site[1], amount=HOME_COST)

        # 17 happiness
        for c in active_c():
            c["happiness"] = self._happiness(c)
            c["unhappy_days"] = c["unhappy_days"] + 1 if c["happiness"] < UNHAPPY_BELOW else 0

        # 18 departures
        for c in active_c():
            if c["unhappy_days"] >= DEPART_AFTER:
                amount = c["cash"]
                self._pay(f"c{c['id']}", "outside", amount, "departure")
                self._event("departed", citizen=c["id"], amount=amount)
                c["status"], c["home"], c["job"], c["hired_day"] = "departed", None, None, None

        # 19 arrival
        act = active_c()
        if act and sum(c["happiness"] for c in act) // len(act) >= ARRIVAL_HAPPINESS:
            free = [h["id"] for h in s["homes"] if self._residents(h["id"]) < HOME_CAPACITY]
            if free:
                cid = s["next_citizen_id"]
                s["next_citizen_id"] += 1
                c = {"id": cid, "status": "active", "home": min(free), "job": None, "hired_day": None,
                     "cash": 0, "hunger": 0, "happiness": 0, "commute": None,
                     "missed_rent": 0, "unhappy_days": 0}
                s["citizens"].append(c)
                self.cit[cid] = c
                amount = ARRIVAL_CASH_MIN + draw(s["seed"], day, "arrival", cid) % (ARRIVAL_CASH_MAX - ARRIVAL_CASH_MIN + 1)
                self._pay("outside", f"c{cid}", amount, "arrival")
                c["happiness"] = self._happiness(c)
                self._event("arrived", citizen=cid, building=c["home"], amount=amount)

        # 20 close the day
        for b in active_b():
            b["revenue"] = b["revenue"][1:] + [self.rev_today.get(b["id"], 0)]
        s["bank"]["receivable"] = sum(b["loan"]["outstanding"] for b in s["businesses"] if b["loan"])

    def _close_loan(self, b):
        """Default: seize cash up to the outstanding amount, write off the rest."""
        ln = b["loan"]
        seized = min(b["cash"], ln["outstanding"])
        self._pay(f"b{b['id']}", "bank", seized, "loan_seizure")
        self._event("loan_default", building=b["id"], amount=ln["outstanding"] - seized)
        b["loan"] = None
        b["credit"] = "defaulted"

    def _liquidate(self, b):
        if b["stock"] > 0:
            cands = [x["id"] for x in self.s["businesses"]
                     if x["status"] == "active" and x["type"] == "shop"
                     and x["id"] != b["id"] and not self._burning(x)]
            best = self._nearest(b["id"], cands)
            qty = 0
            if best:
                buyer = self.biz[best[1]]
                qty = min(b["stock"], buyer["cash"] // LIQUIDATION_PRICE)
                if qty >= 1:
                    self._pay(f"b{buyer['id']}", f"b{b['id']}", qty * LIQUIDATION_PRICE, "liquidation_sale")
                    buyer["stock"] += qty
                    buyer["bought"] += qty
                    b["sold"] += qty
            b["lost"] += b["stock"] - qty
            b["stock"] = 0
        if b["loan"] is not None:
            self._close_loan(b)
        self._pay(f"b{b['id']}", "treasury", b["cash"], "liquidation")
        for c in self._workers(b["id"]):
            c["job"], c["hired_day"] = None, None
        b["status"] = "bankrupt"
        self._set_tile(b["row"], b["col"], ".")
        self._event("bankrupt", building=b["id"])


def check_invariants(city):
    s = city.s
    bal = {}
    for e in city.led:
        assert e["amount"] > 0
        bal[e["from"]] = bal.get(e["from"], 0) - e["amount"]
        bal[e["to"]] = bal.get(e["to"], 0) + e["amount"]
    total = 0
    accts = {"outside": s["outside"], "treasury": s["treasury"], "bank": s["bank"]}
    accts.update({f"b{b['id']}": b for b in s["businesses"]})
    accts.update({f"c{c['id']}": c for c in s["citizens"]})
    for name, a in accts.items():
        assert a["cash"] == bal.get(name, 0), name
        assert name == "outside" or a["cash"] >= 0, name
        total += a["cash"]
    assert total == 0
    assert set(bal) <= set(accts)
    for h in s["homes"]:
        assert city._residents(h["id"]) <= HOME_CAPACITY
    for b in s["businesses"]:
        n = len(city._workers(b["id"]))
        assert n <= (SHOP_JOBS if b["type"] == "shop" else FACTORY_JOBS)
        assert b["produced"] + b["bought"] == b["sold"] + b["lost"] + b["stock"], b
        assert b["status"] == "active" or (n == 0 and b["cash"] == 0 and b["stock"] == 0)
    assert s["bank"]["receivable"] == sum(b["loan"]["outstanding"] for b in s["businesses"] if b["loan"])
