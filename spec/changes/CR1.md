# CR1: Rent on a lease day, with part payments and debt

**From:** product owner. **Applies on top of:** `CITY.md` as it is.

## Why

Today rent is all or nothing. A tenant who is 1 cent short pays nothing, and after two misses in a row is out with no debt. Landlords complain, tenants complain. From now on a tenant pays what they can, the rest becomes a debt that grows, and eviction depends on the size of the debt. Rent is also no longer due for the whole city on the same day: every tenant has their own rent day. Homes next to a park cost more.

## How to read this ticket

This ticket changes `CITY.md`. Where it says a rule is **replaced**, the old text of that rule no longer applies at all. Where it says **changed**, only the named part changes. Everything not named here stays as it is. The engine has one behaviour: the rules of `CITY.md` with this ticket applied. There is no switch back to the old rules, and the tests no longer check them.

`CITY.md`, `formats.md` and `state-schema.json` are not rewritten for you. Where they disagree with this ticket, this ticket wins. `examples/tiny/expected.json` shows the old rules and no longer matches. The new expected values are in `CR1-expected.json` (section "Worked example").

## Constants

Removed: `EVICT_AFTER_MISSES`.

| Name | Value | Meaning |
|---|---|---|
| `PARK_RENT_EXTRA` | 200 | Added to the rent of a home with a park near it |
| `RENT_RESERVE` | 1000 | Cash a tenant keeps on a rent day |
| `LATE_FEE_PCT` | 5 | Fee on a rent debt, percent, when rent is missed |
| `EVICT_DEBT` | 4500 | A tenant whose rent debt is above this is evicted |

`RENT` (1400) stays. `RENT_PERIOD` (7) stays as a number but changes its meaning: it is the number of days between two rent days of the same tenant. There are no city-wide rent days any more, so "days divisible by `RENT_PERIOD`" in `CITY.md` (the constants table, R11, step 14) no longer applies.

## State

A citizen record loses the key `missed_rent` and gets two keys:

| Key | Type | Meaning |
|---|---|---|
| `rent_due` | integer or null | The day the citizen's next rent is due. null when the citizen is homeless or departed |
| `rent_debt` | integer, 0 or more | Rent the citizen still owes, late fees included |

A citizen record now has exactly these keys: `id`, `status`, `home`, `job`, `hired_day`, `cash`, `hunger`, `happiness`, `commute`, `unhappy_days`, `rent_due`, `rent_debt`.

## Rules

**R1, changed.** Item 3: each citizen starts with `rent_due = RENT_PERIOD` and `rent_debt = 0` (and has no `missed_rent`).

**R11, replaced. Rent.** Step 14, every day. The rent of a home is `RENT`, plus `PARK_RENT_EXTRA` if a park tile is within `PARK_RADIUS` of the home tile (the same test as in R24). For every housed citizen whose `rent_due` equals today, in id order:

1. `owed = (rent of the home) + rent_debt`.
2. `paid = min(owed, max(0, cash - RENT_RESERVE))`. So the citizen keeps `RENT_RESERVE` cents if they have that much.
3. Old debt is paid first. `arrears = min(paid, rent_debt)`. The citizen pays the treasury `arrears`, reason `rent_arrears`. Then the citizen pays the treasury `paid - arrears`, reason `rent`. Amounts of 0 are skipped (R16).
4. `rent_debt = owed - paid` and `rent_due = today + RENT_PERIOD`.
5. If `rent_debt` is now above 0, the rent was missed (R22).

Homeless citizens pay no rent. A housed citizen whose `rent_due` is not today is not handled.

**R22, replaced. Missed rent and eviction.** Step 14, inside R11, for a citizen whose `rent_debt` is above 0 after R11.4:

1. `rent_debt = rent_debt + rent_debt * LATE_FEE_PCT // 100`. No money moves for the fee. It is only owed.
2. Event `rent_missed`, with `citizen`, `building` (the home) and `amount` (the `rent_debt` after the fee).
3. If `rent_debt > EVICT_DEBT`, the citizen is evicted: event `evicted`, with `citizen`, `building` (the home left) and `amount` (the `rent_debt`). Then `home`, `job`, `hired_day` and `rent_due` become null. `commute` is not changed. `rent_debt` stays: the debt follows the citizen.

**R43, new. Debt collection.** Step 14, every day, in a second pass after all rent of the day (R11, R22) is done. For every homeless citizen with `rent_debt > 0`, in id order: `paid = min(cash, rent_debt)`. If `paid` is at least 1, the citizen pays the treasury `paid`, reason `rent_arrears`, and `rent_debt` falls by `paid`. A citizen evicted in the first pass today is handled in this pass today. There is no reserve here and no fee.

**R37, changed. Departures.** Before the cash leaves the city, the rent debt is settled. For a departing citizen with `rent_debt > 0`: `paid = min(cash, rent_debt)`, paid to the treasury, reason `rent_arrears` (skipped if 0). The rest of the debt, `rent_debt - paid`, is written off: if it is above 0, an event `debt_written_off` is logged with `citizen` and `amount` (the amount written off). `rent_debt` becomes 0. Then the rule goes on as before: all cash that is left goes to `outside`, reason `departure`, and the event `departed` (after `debt_written_off`) has that cash as `amount`. `rent_due` becomes null, like `home`.

**R38, changed. Arrivals.** The new citizen starts with `rent_due = today + RENT_PERIOD` and `rent_debt = 0`.

Nothing else changes. In particular R21 (benefits) and R24 (happiness) do not look at the debt.

## Order of the day

Step 14 now runs every day: "Rent, missed rent, eviction (R11, R22): housed citizens whose rent is due today, by id. Then debt collection (R43): homeless citizens with a debt, by id."

## Ledger reasons

One new reason, 20 in total:

| Reason | From | To | Step | Rule |
|---|---|---|---|---|
| `rent_arrears` | citizen | `treasury` | 14, 21 | R11, R43, R37 |

## Event types

One new type, 17 in total, and two types get an amount:

| Type | `citizen` | `building` | `row`, `col` | `amount` | Step | Rule |
|---|---|---|---|---|---|---|
| `rent_missed` | the citizen | the home | | the rent debt after the fee | 14 | R22 |
| `evicted` | the citizen | the home left | | the rent debt | 14 | R22 |
| `debt_written_off` | the citizen | | | the amount written off | 21 | R37 |

## Invariants

One new invariant. I1 to I9 stay.

- **I10. Rent books.** `rent_debt` is never below 0. A housed citizen has a `rent_due` that is above the current day. A homeless or departed citizen has `rent_due` null. A departed citizen has `rent_debt` 0.

## Save and load

Save and load (R41, R42) work as before, on the new state. A save file written before this change does not have to load.

## Worked example

Home 6 has a park within 3 tiles, so its rent is 1600. Its tenant has 2100 cents and no debt on their rent day, day 7.

- `owed = 1600`. `paid = min(1600, 2100 - 1000) = 1100`. No old debt, so one entry: citizen to treasury, 1100, `rent`.
- `rent_debt = 500`. The fee is `500 * 5 // 100 = 25`, so `rent_debt = 525`. Event `rent_missed` with amount 525. 525 is not above 4500, so no eviction. `rent_due = 14`.

On day 14 the same tenant has 3000 cents.

- `owed = 1600 + 525 = 2125`. `paid = min(2125, 2000) = 2000`.
- `arrears = min(2000, 525) = 525`: entry 525, `rent_arrears`. Then entry 1475, `rent`.
- `rent_debt = 125`, fee `125 * 5 // 100 = 6`, `rent_debt = 131`. Event `rent_missed` with amount 131. `rent_due = 21`.

`CR1-expected.json` holds, for `examples/tiny/` with seed 42, the hash after each of days 0 to 10 and the ledger, events and state after day 10, in the layout of `examples/tiny/expected.json`. Your engine should reproduce it exactly.

## Tests

New visible tests are in `visible_tests/cr1/`. Visible tests that checked the replaced rules were removed from `visible_tests/`.
