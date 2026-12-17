# Tiny city, 3 days by hand

Files: `map.json`, `citizens.json`, seed 42. `expected.json` holds the full ledger, the events, the hash after days 0 to 3 and the state after day 3. This file derives them step by step. Step numbers are those of CITY.md, section 5. Steps that do nothing on a day are left out.

## The map

```
     col 0 1 2 3 4 5 6 7
row 0    . . . . . . . .
row 1    . H H . P . F .
row 2    # # # # # # # #
row 3    . H . S . # . .
row 4    . . . . H # . .
row 5    . . . . . # S .
row 6    . . H . . . . .
row 7    . . . . . . . .
```

Buildings in reading order, with their entrance (the open adjacent road tile with the lowest (row, col)):

| Id | Type | Tile | Entrance |
|---|---|---|---|
| 1 | home | (1,1) | (2,1) |
| 2 | home | (1,2) | (2,2) |
| 3 | factory | (1,6) | (2,6) |
| 4 | home | (3,1) | (2,1) |
| 5 | shop | (3,3) | (2,3) |
| 6 | home | (4,4) | (4,5) |
| 7 | shop | (5,6) | (5,5) |
| 8 | home | (6,2) | none, no road next to it |

The road tile (4,5) starts with condition 3. All other road tiles start at 1000. The park is at (1,4). Homes 1, 2 and 6 are within 3 of it (distances 3, 2 and 3). Homes 4 and 8 are not (distances 5 and 7).

## Day 0: load

Opening balances from `outside`, in this order: treasury 2000, bank 100000, b3 8000, b5 6000, b7 1500, c1 3000, c2 500, c3 2500, c4 4000, c5 1200, c6 800. That is 11 entries and `outside` is at -129500.

Happiness at load (no commute yet): c1 `80 - 30//2 + 10 = 75`, c2 `80 - 5 + 10 = 85`, c3 `80 - 12 + 10 = 78`, c4 `80 - 0 = 80`, c5 `80 - 22 + 10 = 68`, c6 `80 - 7 = 73`.

## Day 1

**Step 1, fire.** `draw % 120` for businesses 3, 5, 7 is 48, 101, 20. No fire.

**Step 2, hunger.** c1 50, c2 30, c3 45, c4 20, c5 65, c6 35.

**Step 3, jobs.** All job places are free.

| Citizen | From | Path lengths to b3, b5, b7 | Takes |
|---|---|---|---|
| c1 | (2,1) | 5, 2, 7 | b5 |
| c2 | (2,1) | 5, 2, 7 | b5, which is now full |
| c3 | (2,2) | 4, full, 6 | b3 |
| c4 | (2,1) | 5, full, 7 | b3 |
| c5 | (4,5) | 3, full, 1 | b7 |
| c6 | no entrance | no path | nothing |

Five `hired` events.

**Step 4, going to work.** Commutes: c1 2, c2 2, c3 4, c4 5, c5 1. Trips: c1 and c2 use (2,1) (2,2) (2,3). c3 uses (2,2) to (2,6). c4 uses (2,1) to (2,6). c5 uses (4,5) (5,5).

**Step 6, new loans.** Nobody has revenue yet, so every amount is 0. No loan.

**Step 7, production.** b3 has 2 present workers: `2 * 3 = 6` units. Stock 6.

**Step 8, prices.** Both shops have stock 0, below 20: `900 * 105 // 100 = 945`.

**Step 9, wholesale.** b5 is open and has stock 0. Supplier b3. `qty = min(80 - 0, 6, 6000 // 500) = 6`. b5 pays b3 3000. b7 is open, but no factory has stock left, so it orders nothing.

**Step 10, meals.** Hungry (above 40): c1 (50), c3 (45), c5 (65).

- c1: nearest open shop with stock is b5. Price 945, tax `945 * 5 // 100 = 47`. c1 pays b5 898 and the treasury 47. Hunger 20.
- c3: the same at b5. Hunger 15.
- c5: b7 has no stock, so the only candidate is b5, path (4,5) (3,5) (2,5) (2,4) (2,3), length 4. Pays 898 and 47. Hunger 35.

b5 stock is now 3. Meal trips: c1 uses (2,1) (2,2) (2,3). c3 uses (2,2) (2,3). c5 uses the five tiles above.

**Step 11, wages.** Each gross wage of 1000 is 900 to the worker and 100 to the treasury. b3 pays c3, c4. b5 pays c1, c2. b7 pays c5 and has 500 left.

**Step 13, benefits.** c6 is housed and jobless. The treasury has `2000 + 3*47 + 5*100 = 2641`. It pays c6 800 and has 1841.

**Step 15, spoilage.** b5: `(3 * 2 + 99) // 100 = 1`. Stock 2.

**Step 17, road wear.** Trips per tile: (2,1) 4, (2,2) 6, (2,3) 7, (2,4) 3, (2,5) 3, (2,6) 2, (3,5) 1, (4,5) 2, (5,5) 1. New conditions: 996, 994, 993, 997, 997, 998, 999, 1 (from 3), 999.

**Step 18, repair.** (4,5) is below 300, but the treasury has 1841, less than 5000. No repair.

**Step 20, happiness.** c1 `80 - 10 - 2 + 10 = 78`, c2 `80 - 15 - 2 + 10 = 73`, c3 `80 - 7 - 4 + 10 = 79`, c4 `80 - 10 - 5 = 65`, c5 `80 - 17 - 1 + 10 = 72`, c6 `80 - 17 = 63`.

**Step 22, arrival.** Average `430 // 6 = 71`, at least 68. Home 1 has a free place. c7 arrives in home 1 with `10000 + draw % 10001 = 10000 + 9365 = 19365` from `outside`. Happiness `80 + 10 = 90`.

**Step 23, revenue.** b3 3000, b5 `3 * 898 = 2694`, b7 0.

Day 1 ledger, 19 entries: 1 wholesale, 3 food, 3 sales_tax, 5 wage, 5 income_tax, 1 benefit, 1 arrival. Cash after day 1: b3 9000, b5 3694, b7 500, treasury 1841.

## Day 2

**Step 1.** `draw % 120` is 71, 77, 43. No fire.

**Step 2.** c1 40, c2 50, c3 35, c4 40, c5 55, c6 55, c7 20.

**Step 3.** c7 lives in home 1, entrance (2,1). b5 is full. b3 is 5 away, b7 is 7 away. c7 takes b3.

**Step 4.** As on day 1, and c7 commutes 5 along (2,1) to (2,6).

**Step 6.** b5 has 3694, not below `1000 * 2`. b7 has 500, below `1000 * 1`, but its revenue is 0. No loan.

**Step 7.** b3 has 3 present workers: 9 units. Stock 9.

**Step 8.** b5 has stock 2, b7 has stock 0: `945 * 105 // 100 = 992`.

**Step 9.** b5: `qty = min(78, 9, 3694 // 500) = 7`, pays 3500. b7: `qty = min(80, 2, 500 // 500) = 1`, pays 500. b3 stock 1.

**Step 10.** Hungry: c2 (50), c5 (55), c6 (55). c1 and c4 are at 40, which is not above 40.

- c2 buys at b5. Price 992, tax `992 * 5 // 100 = 49`. Pays 943 and 49. Hunger 20.
- c5: b7 is open and has 1 unit, path length 1. Pays 943 and 49. Hunger 25.
- c6 has no entrance. Nothing.

**Step 11.** b3 pays c3, c4, c7 in full (hired on days 1, 1, 2). b5 has `3694 - 3500 + 943 = 1137`: c1 gets 900 and 100 tax. c2 gets `g = 137`, tax 13, net 124. Event `wages_short` for b5, amount 863. b7 has `500 - 500 + 943 = 943`: c5 gets `g = 943`, tax 94, net 849. Event `wages_short` for b7, amount 57.

**Step 13.** c6 gets 800. c7 has a job and gets nothing.

**Step 15.** b5 stock `2 + 7 - 1 = 8`, spoiled 1, stock 7. b7 stock 0.

**Step 16.** b5 and b7 have cash 0: `broke_days` 1 each.

**Step 17.** Trips: (2,1) 5, (2,2) 6, (2,3) 6, (2,4) 3, (2,5) 3, (2,6) 3, (4,5) 2, (5,5) 2. Conditions: 991, 988, 987, 994, 994, 995, 0, 997. Tile (4,5) had condition 1 and is now closed. Event `road_closed`.

**Step 18.** The treasury has 1646. No repair.

**Step 20.** c1 68, c2 78, c3 69, c4 55, c5 77, c6 53, c7 75.

**Step 22.** Average `475 // 7 = 67`, below 68. Nobody arrives.

**Step 23.** b3 `3500 + 500 = 4000`, b5 943, b7 943.

Day 2 ledger, 19 entries: 2 wholesale, 2 food, 2 sales_tax, 6 wage, 6 income_tax, 1 benefit, no arrival. Cash after day 2: b3 10000, b5 0, b7 0, treasury 1646.

## Day 3

**Step 1.** `draw % 120` is 17, 53, 48. No fire.

**Step 2.** c1 60, c2 40, c3 55, c4 60, c5 45, c6 75, c7 40.

**Step 3.** c6 is the only housed citizen without a job and still has no entrance. Nobody is hired.

**Step 4.** Home 6 has lost its only road tile, so it has no entrance. c5 is not present: `commute` null, no trip, no wage. b7 has no present worker, so it is not open today. Everyone else commutes as before.

**Step 6.** b5: cash 0 is below 2000. Revenue window sum `2694 + 943 = 3637`, amount `3 * 3637 = 10911`. Loan of 10911, `installment = (10911 + 3) // 4 = 2728`, `next_due = 10`. b7: cash 0 is below 1000. Amount `3 * 943 = 2829`. Loan of 2829, `installment = 708`, `next_due = 10`. Two `loan_issued` events. The bank has `100000 - 10911 - 2829 = 86260` left and a receivable of `10911 + 2829 = 13740`.

**Step 7.** b3 has 3 present workers (c3, c4, c7): 9 units. Stock `1 + 9 = 10`.

**Step 8.** b5 has stock 7: `992 * 105 // 100 = 1041`, capped at 1000. b7 has stock 0: also 1000.

**Step 9.** b5: `qty = min(80 - 7, 10, 10911 // 500) = min(73, 10, 21) = 10`, pays 5000. b3 stock 0. b7 is not open and orders nothing.

**Step 10.** Hungry: c1 (60), c3 (55), c4 (60), c5 (45), c6 (75). c2 and c7 are at 40, which is not above 40. c1, c3 and c4 buy at b5: price 1000, tax `1000 * 5 // 100 = 50`, so 950 and 50 each. Hunger c1 30, c3 25, c4 30. c5 and c6 have no entrance and buy nothing.

**Step 11.** b3 has `10000 + 5000 = 15000` and pays c3, c4, c7 in full: 12000 left. b5 has `10911 - 5000 + 3 * 950 = 8761` and pays c1 and c2 in full: 6761 left. b7 has no present worker and pays nothing.

**Step 13.** The treasury has `1646 + 3 * 50 + 5 * 100 = 2296`. c6 gets 800, 1496 left. c5 has a job and gets nothing, although c5 could not get to work.

**Step 15.** b5 stock `7 + 10 - 3 = 14`, spoiled `(14 * 2 + 99) // 100 = 1`, stock 13.

**Step 16.** b5 has 6761 and b7 has 2829: `broke_days` back to 0.

**Step 17.** Commutes: c1 and c2 use (2,1) to (2,3). c3 uses (2,2) to (2,6). c4 and c7 use (2,1) to (2,6). Meal trips: c1 and c4 use (2,1) to (2,3), c3 uses (2,2) (2,3).

| Tile | Commutes | Meals | Trips | Condition |
|---|---|---|---|---|
| (2,1) | 4 | 2 | 6 | `991 - 6 = 985` |
| (2,2) | 5 | 3 | 8 | `988 - 8 = 980` |
| (2,3) | 5 | 3 | 8 | `987 - 8 = 979` |
| (2,4) | 3 | 0 | 3 | `994 - 3 = 991` |
| (2,5) | 3 | 0 | 3 | `994 - 3 = 991` |
| (2,6) | 3 | 0 | 3 | `995 - 3 = 992` |

**Step 18.** (4,5) is closed and is the only candidate, but the treasury has 1496. No repair.

**Step 20.** c1 `80 - 15 - 2 + 10 = 73`, c2 `80 - 20 - 2 + 10 = 68`, c3 `80 - 12 - 4 + 10 = 74`, c4 `80 - 15 - 5 = 60`, c5 `80 - 22 + 10 = 68`, c6 `80 - 37 = 43`, c7 `80 - 20 - 5 + 10 = 65`.

**Step 22.** Average `451 // 7 = 64`, below 68. Nobody arrives.

**Step 23.** b3 5000, b5 `3 * 950 = 2850`, b7 0.

Day 3 ledger, 20 entries: 2 loan, 1 wholesale, 3 food, 3 sales_tax, 5 wage, 5 income_tax, 1 benefit. Cash after day 3: b3 12000, b5 6761, b7 2829, treasury 1496, bank 86260, `outside` -148865.

## Checks

- The ledger has 69 entries: 11 + 19 + 19 + 20.
- Money: all cash added up is 0 on every day.
- Goods: b3 made `6 + 9 + 9 = 24` and sold 24. b5 bought `6 + 7 + 10 = 23`, sold 7, lost 3 and holds 13. b7 bought 1 and sold 1.
