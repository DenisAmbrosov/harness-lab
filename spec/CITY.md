# City: the task

A small city runs day by day on a grid map. Citizens live in homes, work in shops and factories, eat, pay rent. Businesses pay wages, borrow, and sometimes fail. Every cent that moves is written to a ledger.

You build the engine of this city as a Python package. There is no user interface in this task.

## 1. What you get, what you build, how it is checked

You get this folder:

| File | What it is |
|---|---|
| `CITY.md` | This file. The rules, the order of the day, the invariants, the engine contract |
| `formats.md` | The two input files: the map file and the citizens file |
| `state-schema.json` | JSON Schema of `state()`, of a ledger entry and of an event |
| `examples/tiny/` | An 8x8 city with 6 citizens, and the expected ledger, events and hashes for 3 days |
| `maps/main/` | The 24x24 city |

You build a Python package named `city` (section 10). Python 3.11 or newer, standard library only. The engine uses no network, no clock, no environment variables and no random number generator. The only source of chance is the draw in G7.

Hidden tests call only the engine contract. They run your engine from the same files and the same seed as a reference engine, and compare against its stored results. After every day they compare `state_hash()` and check the invariants in section 9. The main result is the first day on which the hash differs or an invariant breaks.

Two correct engines built from this file give the same hash on every day. So every rule below has one correct reading. If you find two readings, the order of the day (section 5) and the worked example in `examples/tiny/` decide.

The tiers group the rules by difficulty. They are not switches: the engine always runs all rules.

## 2. Conventions

**G1. Whole numbers only.** Money is in whole cents. Goods, days, distances, hunger and happiness are whole numbers. No floating point value appears in the state, the ledger or the events. Every division in this file is floor division on non-negative numbers (`//` in Python). "X percent of A" always means `A * X // 100`.

**G2. Days.** After loading, the city is at day 0. Nothing has happened yet except the opening balances (R1). `step()` adds 1 to the day and then runs all sub-steps of section 5 for that day. So the first simulated day is day 1.

**G3. Ids.** Homes, shops and factories are buildings. At load, buildings get ids 1, 2, 3, ... in reading order of the map: row 0 first, left to right, then row 1, and so on. Parks, roads and empty tiles have no id. A home built later gets the next unused id (`next_building_id`). Ids are never reused. Citizen ids come from the citizens file. A citizen who arrives later gets the next unused id (`next_citizen_id`).

**G4. Order.** Whenever a rule handles several citizens, businesses or homes, it handles them one at a time in ascending id, compared as integers. Road tiles are handled in ascending (row, col). The effects of one are visible to the next.

**G5. Accounts.** There are five kinds of account. In the ledger they are named by these strings:

| Account | Name in the ledger |
|---|---|
| The world outside the city | `outside` |
| The city treasury | `treasury` |
| The bank | `bank` |
| Citizen with id 7 | `c7` |
| Shop or factory with id 12 | `b12` |

Homes have no account. `outside` is the only door for money into or out of the city, and the only account that may be below zero. Every account starts at 0 (R1).

**G6. Grid, entrances, paths, nearest.**

1. The grid has `rows` x `cols` tiles. Tile (row, col) has row 0 at the top and col 0 at the left. A tile is one of: empty `.`, road `#`, home `H`, shop `S`, factory `F`, park `P`. Every building is one tile.
2. Every road tile has a `condition` from 0 to `ROAD_MAX`. A road tile is open when its condition is above 0 and closed when it is 0.
3. Two tiles are adjacent when they share a side. Diagonals do not count.
4. The entrance of a building is the open road tile adjacent to it with the lowest (row, col). A building with no open adjacent road tile has no entrance.
5. The path from building A to building B is found by breadth-first search over open road tiles. The search starts at the entrance of A. It uses a first-in first-out queue. From each tile it looks at the neighbours in the order north (row - 1), east (col + 1), south (row + 1), west (col - 1). A tile is given a parent the first time it is seen and never again. The path is the entrance of B, its parent, that tile's parent, and so on back to the entrance of A, read in reverse.
6. The length of a path is the number of tiles on it minus 1. If A and B have the same entrance, the path is that one tile and the length is 0.
7. There is no path if A or B has no entrance, or if the search never reaches the entrance of B.
8. "The nearest X from A" means: among the candidates X that have a path from A, the one with the shortest path length. On a tie, the lowest id. Candidates with no path are skipped. If no candidate is left, there is no nearest X and the rule does nothing.
9. A trip along a path uses every tile on the path once, both ends included. Trips are counted per road tile per day (R26).
10. Roads change only in steps 17 and 18. So entrances and paths are the same for all earlier steps of a day.

**G7. Chance.** There is no random number generator. A draw is

```python
draw(seed, day, kind, id) = int(hashlib.sha256(f"{seed}:{day}:{kind}:{id}".encode("utf-8")).hexdigest(), 16)
```

`seed` is the integer given to `from_files`, written in decimal. `day` is the current day. `kind` is `fire` or `arrival`. `id` is a business id or a citizen id. Only R29 and R38 use a draw.

**G8. Words used in the rules.**

- An *active citizen* has status `active`. A *departed* citizen is never handled again.
- A *housed* citizen is active and has a home. A *homeless* citizen is active and has no home.
- An *active business* has status `active`. A *bankrupt* business is never handled again.
- A business is *burning* on day D when it is active and its `fire_until` is D or more.
- The *workers* of a business are the active citizens whose job is that business.
- A worker is *present* today if step 4 says so (R6).
- A shop is *open* today when it is active, not burning, and has at least one present worker.

## 3. Constants

| Name | Value | Meaning |
|---|---|---|
| `WAGE` | 1000 | Gross wage per present worker per day, in cents |
| `INCOME_TAX_PCT` | 10 | Income tax, percent of the gross wage paid |
| `SALES_TAX_PCT` | 5 | Sales tax, percent of the shop price of a meal |
| `RENT` | 1400 | Rent per housed citizen on a rent day |
| `RENT_PERIOD` | 7 | Rent is due on days divisible by this |
| `EVICT_AFTER_MISSES` | 2 | Missed rent days in a row that cause eviction |
| `BENEFIT` | 800 | Treasury payment per housed jobless citizen per day |
| `CASH_CAP` | 60000 | Business cash above this goes to the treasury |
| `WHOLESALE_PRICE` | 500 | Price per unit from factory to shop |
| `LIQUIDATION_PRICE` | 250 | Price per unit when a bankrupt business sells its stock |
| `PRICE_START` | 900 | Shop price of a meal at load |
| `PRICE_MIN` | 700 | Lowest shop price |
| `PRICE_MAX` | 1000 | Highest shop price |
| `PRICE_STEP_PCT` | 5 | Size of one price move, percent |
| `LOW_STOCK` | 20 | Shop stock below this raises the price |
| `HIGH_STOCK` | 100 | Shop stock above this lowers the price |
| `RESTOCK_BELOW` | 30 | A shop orders when its stock is below this |
| `SHOP_TARGET` | 80 | Stock level a shop orders up to |
| `SPOIL_PCT` | 2 | Percent of shop stock lost per day, rounded up |
| `HUNGER_PER_DAY` | 20 | Hunger added each day |
| `HUNGER_MAX` | 100 | Hunger never goes above this |
| `HUNGRY_ABOVE` | 40 | A citizen buys a meal when hunger is above this |
| `MEAL_RELIEF` | 30 | Hunger removed by one meal |
| `UNITS_PER_WORKER` | 3 | Units a factory makes per present worker per day |
| `MIN_FACTORY_WORKERS` | 2 | Present workers a factory needs to make anything |
| `FACTORY_STOCK_MAX` | 200 | Factory stock never goes above this |
| `SHOP_JOBS` | 2 | Job places in a shop |
| `FACTORY_JOBS` | 6 | Job places in a factory |
| `HOME_CAPACITY` | 4 | Places in a home |
| `ROAD_MAX` | 1000 | Condition of a new or repaired road tile |
| `REPAIR_BELOW` | 300 | A road tile below this condition can be repaired |
| `REPAIR_COST` | 5000 | Cost of one road repair |
| `HOME_COST` | 50000 | Cost of building one home |
| `BUILD_BELOW_PCT` | 5 | Build when free home places are below this percent of all places |
| `FIRE_ODDS` | 120 | A fire starts when the draw is divisible by this |
| `FIRE_DAYS` | 5 | Days a fire lasts, the first day included |
| `LOAN_MULTIPLE` | 3 | A loan is this many times the revenue of the last 7 days |
| `LOAN_MIN` | 1000 | No loan below this amount |
| `LOAN_TERM` | 4 | Number of instalments the principal is split into |
| `LOAN_PERIOD` | 7 | Days between loan payments |
| `INTEREST_PCT` | 1 | Interest per payment, percent of the outstanding principal |
| `LOAN_DEFAULT_MISSES` | 2 | Missed payments on one loan that cause default |
| `REVENUE_DAYS` | 7 | Length of the revenue window |
| `BANKRUPT_AFTER` | 14 | Days in a row with zero cash that cause bankruptcy |
| `HAPPY_BASE` | 80 | Start value of the happiness formula |
| `COMMUTE_CAP` | 20 | Largest commute penalty |
| `HOMELESS_PENALTY` | 50 | Happiness lost when homeless |
| `PARK_BONUS` | 10 | Happiness gained with a park near the home |
| `PARK_RADIUS` | 3 | "Near" for parks: `abs(row difference) + abs(col difference)` at most this |
| `UNHAPPY_BELOW` | 20 | A day with happiness below this is an unhappy day |
| `DEPART_AFTER` | 7 | Unhappy days in a row that make a citizen leave |
| `ARRIVAL_HAPPINESS` | 68 | Average happiness needed for an arrival |
| `ARRIVAL_CASH_MIN` | 10000 | Lowest cash a new citizen brings |
| `ARRIVAL_CASH_MAX` | 20000 | Highest cash a new citizen brings |

## 4. Rules

Each rule says in which step of the day it runs. Section 5 lists the steps in order.

### Tier 1: a city that lives

**R1. Load.** `from_files` reads the map file and the citizens file (`formats.md`).

1. Buildings get ids (G3). Each road tile gets the condition from the map file, or `ROAD_MAX`.
2. Each shop and factory starts active, with stock 0, no loan, credit `good`, `fire_until` 0, `broke_days` 0, all counters 0 and a revenue window of seven zeros. A shop starts with price `PRICE_START`. A factory has price `null`.
3. Each citizen starts active, in the home from the file, with `job`, `hired_day` and `commute` null, `missed_rent` 0 and `unhappy_days` 0.
4. Every account starts at 0. Then the opening balances are paid from `outside`, on day 0, with reason `opening`, in this order: treasury, bank, businesses by id, citizens by id. Amounts of 0 are skipped (R16).
5. Each citizen's happiness is set with the formula of R24. `unhappy_days` stays 0.
6. `next_building_id` is the number of buildings plus 1. `next_citizen_id` is the highest citizen id plus 1, or 1 if there are no citizens.

**R2. Ledger.** Money moves only by a transfer from one account to another. Every transfer appends one entry to the ledger: `{"day", "from", "to", "amount", "reason"}`. `amount` is at least 1. `reason` is one of the values in section 6. Entries are appended in the order the transfers happen. Entries are never changed or removed.

**R3. Roads only.** Citizens and goods move along open road tiles only. Every distance in the rules is a path length as defined in G6. Every "nearest" follows G6.8.

**R4. Hunger.** Step 2. For every active citizen: `hunger = min(HUNGER_MAX, hunger + HUNGER_PER_DAY)`.

**R5. Jobs.** Step 3. For every housed citizen without a job: the candidates are the active businesses that are not burning and have fewer workers than job places (R23). The citizen takes a job at the nearest candidate from the citizen's home. `job` is set to the business id and `hired_day` to today. Event `hired`. A citizen with no nearest candidate stays jobless. Homeless citizens never take a job.

**R6. Going to work.** Step 4. First, `commute` is set to null for every active citizen. Then, for every active citizen with a job: the citizen is present today if the employer is not burning and there is a path from the citizen's home to the employer. If present, `commute` is set to the path length and the citizen makes one trip along that path (G6.9). A citizen who is not present keeps the job, makes no trip, and has `commute` null.

**R7. Production.** Step 7. For every active factory with at least `MIN_FACTORY_WORKERS` present workers: it makes `min(present workers * UNITS_PER_WORKER, FACTORY_STOCK_MAX - stock)` units. `stock` and `produced` grow by that number.

**R8. Wholesale.** Step 9. For every open shop with `stock < RESTOCK_BELOW`:

1. The candidates are the active factories that are not burning and have stock of at least 1. The supplier is the nearest candidate from the shop.
2. `qty = min(SHOP_TARGET - shop stock, supplier stock, shop cash // WHOLESALE_PRICE)`.
3. If `qty` is at least 1: the shop pays the supplier `qty * WHOLESALE_PRICE`, reason `wholesale`. Supplier: `stock` falls and `sold` grows by `qty`. Shop: `stock` and `bought` grow by `qty`.

A shop orders at most once a day and from one supplier. A delivery is not a trip.

**R9. Meals.** Step 10. For every housed citizen with `hunger > HUNGRY_ABOVE`:

1. The candidates are the open shops with stock of at least 1. The shop is the nearest candidate from the citizen's home. The price plays no part in the choice.
2. If the citizen's cash is below the shop's price, nothing happens.
3. Otherwise the citizen pays the price (split in R15), `hunger = max(0, hunger - MEAL_RELIEF)`, the shop's `stock` falls by 1 and its `sold` grows by 1. The citizen makes one trip along the path from home to the shop.

A citizen buys at most one meal a day. Homeless citizens buy nothing.

**R10. Wages.** Step 11. Every active business pays each of its present workers a gross wage of `WAGE` (taxed in R14, paid in the order of R17). Workers who are not present are paid nothing. Unpaid wages are not owed later.

**R11. Rent.** Step 14, only on days where `day % RENT_PERIOD == 0`. Every housed citizen with cash of at least `RENT` pays `RENT` to the treasury, reason `rent`, and `missed_rent` is set to 0. Rent is paid in full or not at all (R22). Homeless citizens pay no rent.

**R12. Events.** Things that happen are appended to the event log in the order they happen. An event is `{"day", "type", "citizen", "building", "row", "col", "amount"}`. All seven keys are always there. Keys that do not apply are null. `type` is one of the values in section 7, which also says which keys are set.

**R13. State.** `state()` returns the whole city at the end of the current day as one JSON-ready dict that matches `state-schema.json`. It can be called at any day, day 0 included.

### Tier 2: rules that interact

**R14. Income tax.** Tax is withheld by the employer. For a gross wage `g` paid: `tax = g * INCOME_TAX_PCT // 100`. The business pays the worker `g - tax`, reason `wage`. Then the business pays the treasury `tax`, reason `income_tax`. Example: `g = 1000` gives the worker 900 and the treasury 100.

**R15. Sales tax.** Tax is inside the shop price. It applies to meals only, not to wholesale and not to liquidation sales. For a meal at price `p`: `tax = p * SALES_TAX_PCT // 100`. The citizen pays the shop `p - tax`, reason `food`. Then the citizen pays the treasury `tax`, reason `sales_tax`. Example: `p = 945` gives the shop 898 and the treasury 47. The citizen pays 945 in total.

**R16. Rounding.** All amounts are whole cents. Percentages are floored (G1), and the rule says who gets the rest. A transfer of 0 is never made and never written to the ledger.

**R17. Short wages.** Step 11. A business pays its present workers in the order of hiring: ascending (`hired_day`, citizen id). For each worker in that order: `g = min(WAGE, business cash)`. If `g` is 0, the worker gets nothing. Otherwise `g` is paid as in R14. After the last worker, if the sum of `WAGE - g` over the present workers is above 0, one event `wages_short` is logged with that sum as `amount`. Example: a shop has 1137 cents and two present workers. The first gets `g = 1000` (900 and 100 tax). The second gets `g = 137` (124 and 13 tax). The event amount is 863.

**R18. Shop prices.** Step 8. For every active shop, with its stock as it is at that moment (before today's wholesale and meals):

- if `stock < LOW_STOCK`: `price = min(PRICE_MAX, price * (100 + PRICE_STEP_PCT) // 100)`
- else if `stock > HIGH_STOCK`: `price = max(PRICE_MIN, price * (100 - PRICE_STEP_PCT) // 100)`
- else the price stays.

**R19. Spoilage.** Step 15. For every active shop: `spoiled = (stock * SPOIL_PCT + 99) // 100`. This is 2 percent rounded up, so a shop with any stock loses at least 1 unit a day. `stock` falls and `lost` grows by `spoiled`. Factory stock does not spoil.

**R20. Cash cap.** Step 12. Every active business with `cash > CASH_CAP` pays `cash - CASH_CAP` to the treasury, reason `profit_tax`.

**R21. Benefits.** Step 13. For every housed citizen without a job: if the treasury has at least `BENEFIT`, it pays the citizen `BENEFIT`, reason `benefit`. Otherwise that citizen gets nothing today. A citizen with a job gets no benefit, present or not. Homeless citizens get no benefit.

**R22. Missed rent and eviction.** Step 14, on rent days. A housed citizen with cash below `RENT` pays nothing. `missed_rent` grows by 1 and an event `rent_missed` is logged. `missed_rent` counts missed rent days in a row: paying rent sets it back to 0 (R11). When `missed_rent` reaches `EVICT_AFTER_MISSES`, the citizen is evicted in the same step: event `evicted` (after the `rent_missed` event), then `home`, `job` and `hired_day` become null and `missed_rent` becomes 0. `commute` is not changed by eviction, so today's commute still counts in R24. An evicted citizen is homeless and has lost the job. Nothing in the rules gives a homeless citizen a home again.

**R23. Capacity.** A home has at most `HOME_CAPACITY` housed citizens. A shop has at most `SHOP_JOBS` workers and a factory at most `FACTORY_JOBS`. A citizen has at most one home and one job. A place is free again as soon as its citizen is evicted, leaves the city, or loses the job.

**R24. Happiness.** Step 20, for every active citizen:

```
h = HAPPY_BASE
h = h - hunger // 2
if commute is not null:  h = h - min(commute, COMMUTE_CAP)
if homeless:             h = h - HOMELESS_PENALTY
if housed and a park tile is within PARK_RADIUS of the home tile:  h = h + PARK_BONUS
happiness = max(0, min(100, h))
```

The park distance is `abs(row difference) + abs(col difference)` between the home tile and the park tile. Roads play no part in it. Then: if `happiness < UNHAPPY_BELOW`, `unhappy_days` grows by 1, otherwise it is set to 0.

**R25. Determinism.** The same map file, citizens file and seed always give the same state, ledger and events on every day. Nothing else may influence the result: not the clock, not the machine, not the order of a set or a dict.

**R26. Road wear.** Step 17. Every open road tile loses 1 condition for every trip that used it today (commutes from R6 and meal trips from R9): `condition = max(0, condition - trips)`. A tile whose condition reaches 0 is closed, with an event `road_closed`. Trip counts start at 0 every day and are not part of the state.

**R27. Closed roads.** A closed road tile is not part of any entrance or path (G6). From the next step on, paths go around it. A worker with no path to work is not present and is paid nothing (R6, R10). A citizen with no path to a shop buys nothing (R9). A closed tile stays closed until it is repaired (R28).

**R28. Road repair.** Step 18. The candidates are all road tiles with `condition < REPAIR_BELOW`, closed tiles included. If there is a candidate and the treasury has at least `REPAIR_COST`: the candidate with the lowest condition is repaired, on a tie the lowest (row, col). The treasury pays `REPAIR_COST` to `outside`, reason `road_repair`. The tile's condition becomes `ROAD_MAX`, so a closed tile is open again. Event `road_repaired`. At most one tile is repaired per day.

**R29. Fire.** Step 1. For every active business, in one pass by id:

1. If `fire_until` is above 0 and equals `day - 1`: event `fire_ended`.
2. If the business is not burning and `draw(seed, day, "fire", id) % FIRE_ODDS == 0`: `fire_until = day + FIRE_DAYS - 1` and event `fire_started`.

While a business is burning: it hires nobody (R5), none of its workers is present (R6), so it produces nothing, pays no wages and, if it is a shop, is not open. A burning factory is not a supplier (R8). A burning shop is not a buyer of liquidated stock (R36). Everything else goes on: prices, spoilage, loan payments, the cash cap and the bankruptcy count. Homes do not burn.

### Tier 3: the hard ones

**R30. Revenue window.** Each business keeps `revenue`, a list of exactly `REVENUE_DAYS` numbers, oldest first. The revenue of a day is the sum of the ledger entries of that day with reason `food` or `wholesale` paid to the business. In step 23, every active business drops the first number and appends today's revenue. So during steps 1 to 22 of day D the list holds days D-7 to D-1, and after the day it holds days D-6 to D.

**R31. Borrowing.** Step 6. An active business takes a loan when all of these hold:

1. it has no loan,
2. its credit is `good`,
3. `cash < WAGE * (number of its workers)`, counted at this moment, present or not,
4. `amount = min(LOAN_MULTIPLE * sum(revenue), bank cash)` is at least `LOAN_MIN`.

The bank pays the business `amount`, reason `loan`. The business gets a loan record: `principal = amount`, `outstanding = amount`, `installment = (amount + LOAN_TERM - 1) // LOAN_TERM`, `next_due = day + LOAN_PERIOD`, `missed = 0`. Event `loan_issued`. A business has at most one loan at a time.

**R32. Loan payments.** Step 5, before new loans and before wages. For every active business with a loan whose `next_due` is today:

1. `interest = outstanding * INTEREST_PCT // 100`, `part = min(installment, outstanding)`, `due = part + interest`.
2. If `cash >= due`: the business pays the bank `part`, reason `loan_principal`, then `interest`, reason `loan_interest`. `outstanding` falls by `part`. If `outstanding` is now 0, the loan record is removed (`loan` becomes null) and an event `loan_repaid` is logged. Otherwise `next_due` grows by `LOAN_PERIOD`.
3. If `cash < due`: R33.

Interest is charged only when a payment is made. Example: a loan of 10911 has `installment = 2728`. The first payment is `part = 2728` and `interest = 109`.

**R33. Missed payments and default.** Step 5. If `cash < due`, nothing is paid. `missed` grows by 1 and an event `loan_payment_missed` is logged with `due` as `amount`. `missed` counts all missed payments of this loan and is never set back. If `missed` is below `LOAN_DEFAULT_MISSES`, `next_due` grows by `LOAN_PERIOD`. If `missed` reaches `LOAN_DEFAULT_MISSES`, the loan defaults:

1. `seized = min(cash, outstanding)`. The business pays the bank `seized`, reason `loan_seizure`.
2. The rest, `outstanding - seized`, is written off. No money moves for it. Event `loan_default` with the written-off amount as `amount` (it can be 0).
3. The loan record is removed. The business's credit becomes `defaulted`. It stays active and never gets a loan again.

**R34. The bank's books.** A loan is not negative cash. Lending moves cash from the bank to the business. The amount still owed is kept in the loan record as `outstanding`. `bank.receivable` in the state is always the sum of `outstanding` over all loan records. No cash account except `outside` is ever below zero.

**R35. Bankruptcy.** Step 16. For every active business: if `cash == 0`, `broke_days` grows by 1, otherwise it is set to 0. If `broke_days` reaches `BANKRUPT_AFTER`, the business goes bankrupt right away (R36), before the next business is looked at. Burning businesses and businesses without workers are counted like all others.

**R36. Liquidation.** Step 16. A bankrupt business is wound up in this order:

1. Stock. If `stock > 0`: the candidates are the active shops that are not burning, other than the business itself. The buyer is the nearest candidate from the bankrupt business. `qty = min(stock, buyer cash // LIQUIDATION_PRICE)`, or 0 if there is no buyer. If `qty` is at least 1, the buyer pays the bankrupt business `qty * LIQUIDATION_PRICE`, reason `liquidation_sale`. The buyer's `stock` and `bought` grow by `qty`, and the bankrupt business's `sold` grows by `qty`. What is not sold is destroyed: the bankrupt business's `lost` grows by it and its `stock` becomes 0. This is not a trip and is not revenue.
2. Loan. If the business has a loan, it is closed as in R33 steps 1 to 3 (`loan_seizure`, event `loan_default`).
3. Cash. Any cash left goes to the treasury, reason `liquidation`.
4. Workers. Every worker of the business loses the job: `job` and `hired_day` become null. `commute` is not changed, so today's commute still counts in R24. No event per worker.
5. Tile. The business's status becomes `bankrupt`. Its tile becomes empty (`.`) and can be built on (R39). Event `bankrupt`.

The record of the bankrupt business stays in the state with cash 0, stock 0 and no loan. Its other fields keep their last values.

**R37. Departures.** Step 21. Every active citizen with `unhappy_days >= DEPART_AFTER` leaves the city. All the citizen's cash goes to `outside`, reason `departure`. Event `departed` with that cash as `amount` (it can be 0). The citizen's status becomes `departed`, and `home`, `job` and `hired_day` become null. The record stays in the state with cash 0. Its other fields keep their last values.

**R38. Arrivals.** Step 22. At most one citizen arrives per day. Let `n` be the number of active citizens after step 21. A citizen arrives when all of these hold:

1. `n > 0`,
2. `(sum of happiness of the active citizens) // n >= ARRIVAL_HAPPINESS`,
3. at least one home has a free place.

The new citizen gets id `next_citizen_id`, which then grows by 1. The home is the home with the lowest id that has a free place. The citizen brings `ARRIVAL_CASH_MIN + draw(seed, day, "arrival", id) % (ARRIVAL_CASH_MAX - ARRIVAL_CASH_MIN + 1)` cents, paid from `outside`, reason `arrival`. The citizen starts active, with hunger 0, `job`, `hired_day` and `commute` null, `missed_rent` 0, `unhappy_days` 0, and happiness from the formula of R24. Event `arrived`.

**R39. Building homes.** Step 19. Let `places = HOME_CAPACITY * (number of homes)` and `free = places - (number of housed citizens)`. The treasury builds one home when all of these hold:

1. `free * 100 < BUILD_BELOW_PCT * places`,
2. the treasury has at least `HOME_COST`,
3. there is an empty tile with at least one open road tile adjacent to it.

The site is such a tile with the lowest (row, col). The treasury pays `HOME_COST` to `outside`, reason `build_home`. The tile becomes a home (`H`) with id `next_building_id`, which then grows by 1. Event `home_built`. The new home is empty. At most one home is built per day.

**R40. The treasury never goes below zero.** The treasury spends in this order within a day: benefits (step 13), one road repair (step 18), one home (step 19). Each payment is made only if the treasury holds the full amount at that moment. Otherwise it is skipped, not delayed and not paid in part.

**R41. Save and load.** `save(path)` writes the whole city to one file. `City.load(path)` gives back a city with the same `state()`, `ledger()`, `events()` and `state_hash()`. The file format is fixed in section 10. `state()`, `ledger()` and `events()` together are the whole city. The engine keeps nothing else that can change a later day.

**R42. Resume equivalence and the hash.** Save at any day N, load, and continue: on every later day the hash is the same as in a run that was never interrupted. `state_hash()` is defined in section 10.

## 5. Order of the day

`step()` first adds 1 to the day. Then it runs these steps, each one for all citizens or businesses before the next step starts.

| Step | What | Rules | Who, in which order |
|---|---|---|---|
| 1 | Fire ends, fire starts | R29 | active businesses by id |
| 2 | Hunger rises | R4 | active citizens by id |
| 3 | Jobs | R5, R23 | housed jobless citizens by id |
| 4 | Going to work | R6, R27 | active citizens by id |
| 5 | Loan payments, defaults | R32, R33 | active businesses by id |
| 6 | New loans | R31 | active businesses by id |
| 7 | Production | R7 | active factories by id |
| 8 | Shop prices | R18 | active shops by id |
| 9 | Wholesale | R8 | open shops by id |
| 10 | Meals | R9, R15 | housed citizens by id |
| 11 | Wages | R10, R14, R17 | active businesses by id, workers by (`hired_day`, id) |
| 12 | Cash cap | R20 | active businesses by id |
| 13 | Benefits | R21, R40 | housed jobless citizens by id |
| 14 | Rent, eviction (rent days only) | R11, R22 | housed citizens by id |
| 15 | Spoilage | R19 | active shops by id |
| 16 | Bankruptcy, liquidation | R35, R36 | active businesses by id |
| 17 | Road wear, closures | R26 | road tiles by (row, col) |
| 18 | One road repair | R28, R40 | lowest condition, then (row, col) |
| 19 | One new home | R39, R40 | lowest (row, col) site |
| 20 | Happiness | R24 | active citizens by id |
| 21 | Departures | R37 | active citizens by id |
| 22 | One arrival | R38 | |
| 23 | Revenue window moves | R30 | active businesses by id |

Notes on the order:

- Step 5 is one full pass over all businesses. Step 6 is a second full pass. So a loan repaid in step 5 can be followed by a new loan in step 6 of the same day.
- A citizen hired in step 3 is present in step 4 of the same day and is paid in step 11.
- "Open shop" (G8) is fixed by step 4 and holds for steps 9 and 10.
- In step 16 the cash test uses the cash after steps 11 and 12. A business that pays out all it has in wages has cash 0 that day.

## 6. Ledger reasons

`reason` is exactly one of these 19 strings.

| Reason | From | To | Step | Rule |
|---|---|---|---|---|
| `opening` | `outside` | any account | load, day 0 | R1 |
| `loan_principal` | business | `bank` | 5 | R32 |
| `loan_interest` | business | `bank` | 5 | R32 |
| `loan_seizure` | business | `bank` | 5, 16 | R33, R36 |
| `loan` | `bank` | business | 6 | R31 |
| `wholesale` | shop | factory | 9 | R8 |
| `food` | citizen | shop | 10 | R15 |
| `sales_tax` | citizen | `treasury` | 10 | R15 |
| `wage` | business | citizen | 11 | R14 |
| `income_tax` | business | `treasury` | 11 | R14 |
| `profit_tax` | business | `treasury` | 12 | R20 |
| `benefit` | `treasury` | citizen | 13 | R21 |
| `rent` | citizen | `treasury` | 14 | R11 |
| `liquidation_sale` | shop | bankrupt business | 16 | R36 |
| `liquidation` | bankrupt business | `treasury` | 16 | R36 |
| `road_repair` | `treasury` | `outside` | 18 | R28 |
| `build_home` | `treasury` | `outside` | 19 | R39 |
| `departure` | citizen | `outside` | 21 | R37 |
| `arrival` | `outside` | citizen | 22 | R38 |

## 7. Event types

`type` is exactly one of these 16 strings. The columns say which keys are set. All other keys are null.

| Type | `citizen` | `building` | `row`, `col` | `amount` | Step | Rule |
|---|---|---|---|---|---|---|
| `fire_ended` | | the business | | | 1 | R29 |
| `fire_started` | | the business | | | 1 | R29 |
| `hired` | the citizen | the employer | | | 3 | R5 |
| `loan_repaid` | | the business | | | 5 | R32 |
| `loan_payment_missed` | | the business | | the payment that was due | 5 | R33 |
| `loan_default` | | the business | | the amount written off | 5, 16 | R33, R36 |
| `loan_issued` | | the business | | the loan amount | 6 | R31 |
| `wages_short` | | the business | | the gross wages not paid | 11 | R17 |
| `rent_missed` | the citizen | the home | | | 14 | R22 |
| `evicted` | the citizen | the home left | | | 14 | R22 |
| `bankrupt` | | the business | | | 16 | R36 |
| `road_closed` | | | the tile | | 17 | R26 |
| `road_repaired` | | | the tile | `REPAIR_COST` | 18 | R28 |
| `home_built` | | the new home | the tile | `HOME_COST` | 19 | R39 |
| `departed` | the citizen | | | the cash taken out | 21 | R37 |
| `arrived` | the citizen | the home | | the cash brought in | 22 | R38 |

## 8. State

`state()` returns a dict with exactly the keys in `state-schema.json`. In short:

| Key | Content |
|---|---|
| `day`, `seed`, `rows`, `cols` | Integers |
| `tiles` | List of `rows` strings of `cols` characters, the map as it is now |
| `roads` | One `{"row", "col", "condition"}` per road tile, in (row, col) order, closed tiles included |
| `homes` | One `{"id", "row", "col"}` per home, by id |
| `businesses` | One record per shop and factory, by id, bankrupt ones included |
| `citizens` | One record per citizen, by id, departed ones included |
| `treasury` | `{"cash"}` |
| `bank` | `{"cash", "receivable"}` |
| `outside` | `{"cash"}`, zero or negative |
| `next_building_id`, `next_citizen_id` | Integers |

Values are integers, strings, null, lists and dicts. There are no floats and no booleans. Who lives in a home and who works in a business is read from the citizens' `home` and `job`. Lists are in the order given above, because list order is part of the hash.

## 9. Invariants

These hold after loading and after every day.

- **I1. Money is never created or lost.** The cash of all accounts added up, `outside` included, is 0.
- **I2. No account below zero,** except `outside`.
- **I3. Balances match the ledger.** For every account: cash = (sum of entries paid to it) - (sum of entries paid from it). Every ledger amount is at least 1.
- **I4. Capacity.** No home above `HOME_CAPACITY`, no business above its job places. Every `home` is the id of a home. Every `job` is the id of an active business. A homeless or departed citizen has no job.
- **I5. Goods add up.** For every business: `produced + bought = sold + lost + stock`. A bankrupt business has stock 0, cash 0, no loan and no workers.
- **I6. Loans add up.** `bank.receivable` is the sum of `outstanding` over all loan records. For every loan, `0 < outstanding <= principal`.
- **I7. Ranges.** Hunger and happiness are from 0 to 100. A shop price is from `PRICE_MIN` to `PRICE_MAX`. A road condition is from 0 to `ROAD_MAX`. Factory stock is at most `FACTORY_STOCK_MAX`.
- **I8. Determinism.** Same files and same seed give the same hash on every day (R25).
- **I9. Resume equivalence.** Save at day N, load, continue: the same hashes as a run without a break (R42).

## 10. Engine contract

A package `city` that can be imported from the root of the repository (`import city`). It has one class, `city.City`.

| Call | What it does |
|---|---|
| `City.from_files(map_path, citizens_path, seed)` | Class method. Loads the two files (R1) and returns a city at day 0. `seed` is an `int`. The paths are `str` or `os.PathLike` |
| `city.step(days=1)` | Runs `days` whole days (section 5). `days` is an `int` of 0 or more. Returns `None` |
| `city.state()` | Returns the state as a new dict (section 8). Changing the returned dict does not change the city |
| `city.ledger()` | Returns a new list of all ledger entries since load, oldest first (R2) |
| `city.events()` | Returns a new list of all events since load, oldest first (R12) |
| `city.state_hash()` | Returns the hash below as a string of 64 lowercase hex characters |
| `city.save(path)` | Writes the save file below to `path` |
| `City.load(path)` | Class method. Reads a save file and returns the city it holds |

**The canonical text** of the city is

```python
json.dumps(
    {"events": city.events(), "ledger": city.ledger(), "state": city.state()},
    sort_keys=True, separators=(",", ":"), ensure_ascii=True,
)
```

**The hash** is `hashlib.sha256(text.encode("utf-8")).hexdigest()` of the canonical text. So the hash covers the state, the whole ledger and the whole event log.

**The save file** holds exactly the bytes of the canonical text, UTF-8, with nothing before or after. So the SHA-256 of the file equals `state_hash()`. `City.load` must accept every such file whose content is a valid city, also one that was not written by your engine. A valid city matches `state-schema.json` and holds invariants I1 to I7.

Ledger entries and events are flat dicts with the keys named in R2 and R12. Their schemas are under `$defs` in `state-schema.json`.

## 11. Worked example

`examples/tiny/` holds a small map, a citizens file and `expected.json` with the ledger, the events and the hash after days 0, 1, 2 and 3 for seed 42. `examples/tiny/WALKTHROUGH.md` derives every entry by hand, step by step. Your engine should reproduce that file exactly.
