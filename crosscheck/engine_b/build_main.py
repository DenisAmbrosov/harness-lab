import json, sys
T = [
"........................",
".................SHHF...",
".####################...",
".#H.H#.S..#.............",
".#...#H..H#.............",
".#P..#F...#.............",
".#H.H#....#.............",
".##########...#########.",
".#.S.#H.H.#...#H.H#.S.#.",
".#...#P...#...#...#...#.",
".#H..#...F#...#..P#F..#.",
".#..H#.S..#...#H..#.H.#.",
".######################.",
".#H..#.F..#...#.S.#H..#.",
".#...#...P#...#...#P..#.",
".#S..#H...#...#H..#..H#.",
".#..H#..H.#...#...#...#.",
".##########...#########.",
".#H.H#.S..#.............",
".#P..#...H#.............",
".#...#H...#.............",
".##########.............",
"........................",
"........................",
]
assert len(T) == 24 and all(len(r) == 24 for r in T)
ids = {}
n = 1
homes = []
for r in range(24):
    for c in range(24):
        if T[r][c] in "HSF":
            ids[(r, c)] = n
            if T[r][c] == "H": homes.append((n, r, c))
            assert any(0 <= r+dr < 24 and 0 <= c+dc < 24 and T[r+dr][c+dc] == "#" for dr, dc in ((-1,0),(0,1),(1,0),(0,-1))), (r, c)
            n += 1
print("buildings", n - 1, "homes", len(homes), file=sys.stderr)
print({k: (v, T[k[0]][k[1]]) for k, v in ids.items()}, file=sys.stderr)
P = json.load(open("main_params.json"))
m = {"rows": 24, "cols": 24, "tiles": T,
     "treasury_cash": P["treasury_cash"], "bank_cash": P["bank_cash"],
     "shop_cash": P["shop_cash"], "factory_cash": P["factory_cash"],
     "business_cash": P["business_cash"], "road_condition": P["road_condition"]}
json.dump(m, open("main/map.json", "w"), indent=1)
# citizens: fill homes in id order, P["per_home"] gives residents per home id (default 3)
cz = []
cid = 1
for hid, r, c in homes:
    k = P["per_home"].get(str(hid), P["default_per_home"])
    for j in range(k):
        if str(hid) in P["poor_homes"]:
            cash = 900 + (cid * 211) % 700
        else:
            cash = 3000 + (cid * 937) % 9000
        cz.append({"id": cid, "home": hid, "cash": cash, "hunger": (cid * 13) % 40})
        cid += 1
json.dump({"citizens": cz}, open("main/citizens.json", "w"), indent=1)
print("citizens", len(cz), file=sys.stderr)
