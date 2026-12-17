# CR3: Pay rises and income tax in bands

**From:** product owner. **Applies on top of:** `CITY.md` with CR1 and CR2 applied.

## Why

Everyone earns the same wage forever and pays a flat 10 percent. The council wants two things: people who stay in a job earn more over time, and income tax depends on what a person earned so far this week, in three bands. People who earned little in a week get their tax back at the end of the week.

## How to read this ticket

As before: **replaced** means the old rule text is gone, **changed** means only the named part changes, everything else stays, CR1 and CR2 included. The engine has one behaviour: `CITY.md` with CR1, CR2 and CR3 applied. This ticket wins over the older files. The new expected values are in `CR3-expected.json`.

## Constants

Removed: `INCOME_TAX_PCT`.

| Name | Value | Meaning |
|---|---|---|
| `RAISE_STEP` | 50 | Added to the daily wage per step of seniority |
| `RAISE_EVERY` | 7 | Days in the same job per step |
| `RAISE_MAX_STEPS` | 6 | Most steps a worker can have |
| `TAX_WEEK` | 7 | Length of a tax week. It ends on days divisible by this |
| `TAX_BAND_1` | 5000 | Week's gross up to this is taxed at `TAX_PCT_1` |
| `TAX_BAND_2` | 7000 | Week's gross above `TAX_BAND_1` and up to this is taxed at `TAX_PCT_2` |
| `TAX_PCT_1` | 10 | Percent |
| `TAX_PCT_2` | 20 | Percent |
| `TAX_PCT_3` | 35 | Percent, on the week's gross above `TAX_BAND_2` |
| `REFUND_BELOW` | 3000 | A week's gross below this gets the week's tax back |

## State

A citizen record gets two keys:

| Key | Type | Meaning |
|---|---|---|
| `week_gross` | integer, 0 or more | Gross wages paid to the citizen in the current tax week |
| `week_tax` | integer, 0 or more | Income tax withheld from the citizen in the current tax week |

Both are 0 at load and for a new arrival.

## Rules

**R10, changed. Wages.** The gross wage is no longer `WAGE` for everyone. The wage of a worker on day `D` is

```
wage = WAGE + RAISE_STEP * min(RAISE_MAX_STEPS, (D - hired_day) // RAISE_EVERY)
```

So a worker earns 1000 in the first 7 days of a job, 1050 from the day `hired_day + 7`, and 1300 from the day `hired_day + 42` on. A citizen who loses a job and takes a new one starts again at `WAGE`.

**R17, changed. Short wages.** `g = min(wage of this worker, business cash)`. The amount of the event `wages_short` is the sum of `wage - g` over the present workers.

**R31, changed. Borrowing.** Condition 3 becomes: `cash < (sum of today's wages of its workers)`, present or not, each wage as in R10.

**R14, replaced. Income tax.** Tax is withheld by the employer, on the worker's gross of the tax week so far. The tax on a week's gross `x` is

```
T(x) = min(x, TAX_BAND_1) * TAX_PCT_1 // 100
     + max(0, min(x, TAX_BAND_2) - TAX_BAND_1) * TAX_PCT_2 // 100
     + max(0, x - TAX_BAND_2) * TAX_PCT_3 // 100
```

Each of the three lines is floored on its own. For a gross wage `g` paid to a worker whose `week_gross` is `w`: `tax = T(w + g) - T(w)`. The business pays the worker `g - tax`, reason `wage`. Then the business pays the treasury `tax`, reason `income_tax`. Then `week_gross` grows by `g` and `week_tax` grows by `tax`. Amounts of 0 are skipped (R16), also when the whole wage goes to tax.

The week is the citizen's, not the job's: a citizen who changes jobs inside a tax week keeps `week_gross` and `week_tax`.

**R46, new. End of the tax week.** New step 13a, after step 13, only on days where `day % TAX_WEEK == 0`. For every active citizen, in id order:

1. If `week_tax > 0` and `week_gross < REFUND_BELOW` and the treasury has at least `week_tax`: the treasury pays the citizen `week_tax`, reason `tax_refund`. If the treasury does not have the full amount, there is no refund (R40).
2. `week_gross` and `week_tax` are set to 0, refund or not.

Homeless citizens are handled too. Departed citizens are not: their record keeps its last values.

**R40, changed.** The treasury now spends in this order within a day: benefits (step 13), tax refunds (step 13a), one road repair (step 18), one home (step 19).

## Order of the day

One new step:

| Step | What | Rules | Who, in which order |
|---|---|---|---|
| 13a | End of the tax week (only on days divisible by `TAX_WEEK`) | R46, R40 | active citizens by id |

Note that on such a day the refund (step 13a) comes before rent (step 14).

## Ledger reasons

One new reason, 22 in total:

| Reason | From | To | Step | Rule |
|---|---|---|---|---|
| `tax_refund` | `treasury` | citizen | 13a | R46 |

## Event types

No new types.

## Invariants

I7 gets one more line: `week_gross` and `week_tax` are never below 0, and `week_tax` is never above `week_gross`.

## Save and load

Save and load work as before, on the new state. A save file written before this change does not have to load.

## Worked example

A worker is hired on day 1 and is paid in full every day.

| Day | Wage (R10) | `week_gross` before | Tax | Net | `week_gross` after |
|---|---|---|---|---|---|
| 1 to 5 | 1000 | 0, 1000, ... 4000 | 100 each day | 900 | 5000 after day 5 |
| 6 | 1000 | 5000 | `T(6000) - T(5000) = 700 - 500 = 200` | 800 | 6000 |
| 7 | 1000 | 6000 | `T(7000) - T(6000) = 900 - 700 = 200` | 800 | 7000 |
| 8 | 1050 | 0 (new week) | `T(1050) = 105` | 945 | 1050 |
| 14 | 1050 | 6300 | `T(7350) - T(6300) = 1022 - 760 = 262` | 788 | 7350 |

On day 14: `T(7350) = 500 + 400 + 350 * 35 // 100 = 500 + 400 + 122 = 1022` and `T(6300) = 500 + 1300 * 20 // 100 = 760`.

A second worker was paid only on days 5 and 6 of the first week (the employer burned on the other days): `week_gross = 2000`, `week_tax = 200` on day 7. In step 13a of day 7 the treasury holds 5000, so it pays 200, reason `tax_refund`, and both keys go to 0.

`CR3-expected.json` holds, for `examples/tiny/` with seed 42, the hash after each of days 0 to 10 and the ledger, events and state after day 10.

## Tests

New visible tests are in `visible_tests/cr3/`. Visible tests that checked the replaced rules were removed from `visible_tests/`.
