# CR4: Buses

**From:** product owner. **Applies on top of:** `CITY.md` with CR1, CR2 and CR3 applied.

## Why

People walk to work however far it is, for free, and it only costs them happiness. The city starts a bus service. A long way to work is a bus ride: it costs a fare and takes less time than the walk. The service costs the treasury money on every day it is used, and if the treasury cannot pay, the buses stay in the depot the next day. Without a bus, a very long way is too far to walk. A worker whose trip takes too long arrives late and is paid less that day.

## How to read this ticket

As before: **replaced** means the old rule text is gone, **changed** means only the named part changes, everything else stays, CR1 to CR3 included. The engine has one behaviour: `CITY.md` with CR1 to CR4 applied. This ticket wins over the older files. The new expected values are in `CR4-expected.json`.

## Constants

| Name | Value | Meaning |
|---|---|---|
| `BUS_FROM` | 5 | A path to work of this length or more is a bus ride |
| `BUS_FARE` | 150 | Price of one ride to work |
| `BUS_WAIT` | 2 | Time a rider waits for the bus |
| `BUS_SPEED` | 3 | Road tiles a bus covers in the time a walker covers one |
| `WALK_LIMIT` | 12 | Longest path a citizen walks to work |
| `BUS_DAY_COST` | 1200 | What a day with at least one ride costs the treasury |
| `LATE_ABOVE` | 8 | A commute above this is late |
| `LATE_PCT` | 20 | Percent of the wage a late worker loses that day |

## State

- A citizen record gets the key `travel`: `"walk"`, `"bus"` or null. It is null exactly when `commute` is null. Null at load and for a new arrival.
- `commute` changes its meaning: it is now the time of today's trip to work, not the path length (R6).
- The state gets the top-level key `bus_off_day`: an integer. The buses do not run on that day. 0 at load.

## Rules

**R6, replaced. Going to work.** Step 4. First, `commute` and `travel` are set to null for every active citizen. Then, for every active citizen with a job, in id order: the citizen is not present if the employer is burning or there is no path from the citizen's home to the employer. Otherwise let `L` be the length of that path.

1. **Bus.** If `L >= BUS_FROM`, the buses run today (`bus_off_day` is not today) and the citizen's cash is at least `BUS_FARE`: the citizen pays the treasury `BUS_FARE`, reason `bus_fare`. `travel = "bus"` and `commute = BUS_WAIT + (L + BUS_SPEED - 1) // BUS_SPEED`.
2. **Walk.** Otherwise, if `L <= WALK_LIMIT`: `travel = "walk"` and `commute = L`.
3. **Too far.** Otherwise the citizen is not present today.

A citizen who rides or walks is present and makes one trip along the path (G6.9). A bus ride wears the road like a walk: one trip per rider. A citizen who is not present keeps the job, makes no trip, pays no fare and has `commute` and `travel` null.

Meals (R9) are not changed: citizens walk to the shop, whatever the distance, and that trip is not a commute.

**R47, new. Late workers.** A present worker with `commute > LATE_ABOVE` is late. A late worker's wage for the day (R10 as changed by CR3) is cut: `wage = full - full * LATE_PCT // 100`, where `full` is the wage from R10. This cut wage is what R17 uses for `g` and for the amount of `wages_short`, and what R14 taxes. Borrowing (R31, condition 3) does not look at lateness: it sums the full wages. A late worker counts as present everywhere else (R7, G8).

**R48, new. Running the buses.** New step 13b, after step 13a (or after step 13 on days without step 13a). If at least one citizen paid a bus fare today:

- if the treasury has at least `BUS_DAY_COST`: it pays `outside` `BUS_DAY_COST`, reason `bus_cost`.
- otherwise nothing is paid, `bus_off_day = today + 1`, and an event `bus_suspended` is logged. So tomorrow nobody rides (R6): long ways are walked up to `WALK_LIMIT`, and tomorrow there is no bus cost and no new suspension.

On a day without a ride, step 13b does nothing.

**R40, changed.** The treasury now spends in this order within a day: benefits (step 13), tax refunds (step 13a), the bus cost (step 13b), one road repair (step 18), one home (step 19). Bus fares reach the treasury in step 4 and can be spent the same day.

**R24, R22, R36, R37.** The formulas do not change, but `commute` in R24 is now the trip time. Where these rules say that `commute` is not changed (eviction, a lost job) or keeps its last value (departure), the same holds for `travel`.

## Order of the day

One new step:

| Step | What | Rules | Who, in which order |
|---|---|---|---|
| 13b | The bus cost | R48, R40 | at most one transfer |

## Ledger reasons

Two new reasons, 24 in total:

| Reason | From | To | Step | Rule |
|---|---|---|---|---|
| `bus_fare` | citizen | `treasury` | 4 | R6 |
| `bus_cost` | `treasury` | `outside` | 13b | R48 |

## Event types

One new type, 19 in total. It sets no key other than `day` and `type`.

| Type | `citizen` | `building` | `row`, `col` | `amount` | Step | Rule |
|---|---|---|---|---|---|---|
| `bus_suspended` | | | | | 13b | R48 |

## Invariants

I7 gets one more line: for every citizen, `travel` is null exactly when `commute` is null, and `bus_off_day` is at most the current day plus 1.

## Save and load

Save and load work as before, on the new state. `bus_off_day` is part of the state, so a city saved on a day when the treasury could not pay resumes with no buses the next day. A save file written before this change does not have to load.

## Worked example

A worker lives 14 road tiles from the factory (`L = 14`), was hired on day 1 and has 2000 cents on day 3. The buses run.

- `L >= 5` and the worker can pay: entry citizen to treasury, 150, `bus_fare`. `travel = "bus"`, `commute = 2 + (14 + 2) // 3 = 7`. Not late. In R24 the commute costs 7 happiness.

The same worker on a day when `bus_off_day` is today: `L = 14` is above `WALK_LIMIT`, so the worker is not present, earns nothing and has `commute` and `travel` null.

Another worker has `L = 10` and 100 cents. No fare, so they walk: `travel = "walk"`, `commute = 10`. That is above `LATE_ABOVE`, so they are late. In their first week in the job the wage is `1000 - 1000 * 20 // 100 = 800`, and with `week_gross` 0 the tax is `T(800) = 80`: 720 `wage` and 80 `income_tax`.

A worker with `L = 30` on the bus: `commute = 2 + 32 // 3 = 12`, late, wage cut by 20 percent.

If on some day 9 citizens ride (1350 in fares) and the treasury holds 900 after benefits and refunds, it cannot pay 1200: no `bus_cost` entry, `bus_off_day` is the next day, event `bus_suspended`.

`CR4-expected.json` holds, for `examples/tiny/` with seed 42, the hash after each of days 0 to 10 and the ledger, events and state after day 10.

## Tests

New visible tests are in `visible_tests/cr4/`. Visible tests that checked the replaced rules were removed from `visible_tests/`.
