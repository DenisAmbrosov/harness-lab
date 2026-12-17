"""Write the spec data files from the scratch engine and check them."""
import json, sys, hashlib
sys.path.insert(0, ".")
import city as E
from city import City, check_invariants, canonical
from minischema import check
from pathlib import Path
SPEC = str(Path(__file__).resolve().parents[2] / "spec")  # the repo's spec/
import os
schema = json.load(open(f"{SPEC}/state-schema.json"))

def dump_map(m, path):
    lines = ["{", f'  "rows": {m["rows"]},', f'  "cols": {m["cols"]},', '  "tiles": [']
    lines += [f'    "{row}"' + ("," if i < len(m["tiles"]) - 1 else "") for i, row in enumerate(m["tiles"])]
    lines.append("  ],")
    for k in ("treasury_cash", "bank_cash", "shop_cash", "factory_cash"):
        lines.append(f'  "{k}": {m[k]},')
    for k in ("business_cash", "road_condition"):
        lines.append(f'  "{k}": [')
        items = m[k]
        lines += ["    " + json.dumps(o) + ("," if i < len(items) - 1 else "") for i, o in enumerate(items)]
        lines.append("  ]" + ("," if k == "business_cash" else ""))
    lines.append("}")
    open(path, "w").write("\n".join(lines) + "\n")
    assert json.load(open(path)) == m

def dump_citizens(cz, path):
    items = cz["citizens"]
    lines = ["{", '  "citizens": [']
    lines += ["    " + json.dumps(o) + ("," if i < len(items) - 1 else "") for i, o in enumerate(items)]
    lines += ["  ]", "}"]
    open(path, "w").write("\n".join(lines) + "\n")
    assert json.load(open(path)) == cz

def validate(c):
    check_invariants(c)
    check(c.state(), schema, schema)
    for e in c.ledger(): check(e, schema["$defs"]["ledger_entry"], schema)
    for e in c.events(): check(e, schema["$defs"]["event"], schema)

# ---- tiny example ----
os.makedirs(f"{SPEC}/examples/tiny", exist_ok=True)
dump_map(json.load(open("ex/map.json")), f"{SPEC}/examples/tiny/map.json")
dump_citizens(json.load(open("ex/citizens.json")), f"{SPEC}/examples/tiny/citizens.json")
c = City.from_files(f"{SPEC}/examples/tiny/map.json", f"{SPEC}/examples/tiny/citizens.json", 42)
validate(c)
hashes = {"0": c.state_hash()}
for d in (1, 2, 3):
    c.step(); validate(c); hashes[str(d)] = c.state_hash()
exp = {"seed": 42, "days": 3, "hashes": hashes, "ledger": c.ledger(), "events": c.events(), "state": c.state()}
def one_per_line(items, ind="    "):
    return "[\n" + ",\n".join(ind + json.dumps(o) for o in items) + "\n  ]"
st = json.dumps(c.state(), indent=2)
txt = "{\n" + f'  "seed": 42,\n  "days": 3,\n  "hashes": {json.dumps(hashes, indent=4)[:-1]}  }},\n'
txt += f'  "ledger": {one_per_line(c.ledger())},\n  "events": {one_per_line(c.events())},\n'
txt += '  "state": ' + "\n  ".join(st.splitlines()) + "\n}\n"
open(f"{SPEC}/examples/tiny/expected.json", "w").write(txt)
assert json.load(open(f"{SPEC}/examples/tiny/expected.json")) == exp
# save file == canonical text
c.save("/dev/null")
print("tiny hashes", hashes)

# ---- main map ----
os.makedirs(f"{SPEC}/maps/main", exist_ok=True)
dump_map(json.load(open("main/map.json")), f"{SPEC}/maps/main/map.json")
dump_citizens(json.load(open("main/citizens.json")), f"{SPEC}/maps/main/citizens.json")
c = City.from_files(f"{SPEC}/maps/main/map.json", f"{SPEC}/maps/main/citizens.json", 1)
validate(c)
for d in range(120):
    c.step(); validate(c)
print("main validated 120 days; ledger", len(c.led), "events", len(c.evs))
