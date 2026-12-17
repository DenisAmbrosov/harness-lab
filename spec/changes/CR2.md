# CR2: A second bank

**From:** product owner. **Applies on top of:** `CITY.md` with CR1 applied.

## Why

One bank that lends to everyone on the same terms is not a market. The city gets a second bank with its own terms. Each business has a home bank. When a bank is short of cash for a loan, the other bank helps, and that help is paid back. A business that defaults is no longer cut off for good the first time: it moves to the other bank on stricter terms.

## How to read this ticket

As in CR1: **replaced** means the old rule text is gone, **changed** means only the named part changes, everything else stays, CR1 included. The engine has one behaviour: `CITY.md` with CR1 and CR2 applied. This ticket wins over `CITY.md`, `formats.md`, `state-schema.json` and `CR1-expected.json`. The new expected values are in `CR2-expected.json`.

## Constants

Removed: `INTEREST_PCT`, `LOAN_TERM`.

| Name | Value | Meaning |
|---|---|---|
| `BANK2_SHARE_PCT` | 25 | Share of `bank_cash` in the map file that opens bank 2, percent |
| `INTEREST_PCT_BANK1` | 1 | Interest per payment on a loan from bank 1, percent |
| `INTEREST_PCT_BANK2` | 2 | The same for bank 2 |
| `LOAN_TERM_BANK1` | 4 | Number of instalments of a loan from bank 1 |
| `LOAN_TERM_BANK2` | 6 | The same for bank 2 |
| `LOAN_MULTIPLE_WATCH` | 1 | Loan multiple for a business with credit `watch` |
| `BANK_FLOOR` | 20000 | Cash a bank keeps when it pays the other bank |

`LOAN_MULTIPLE` (3) stays, for businesses with credit `good`.

## Accounts

G5, changed. The account `bank` no longer exists. There are two banks, bank 1 and bank 2, with the accounts `bank1` and `bank2`. Wherever a rule says "the bank", this ticket says which one.

## State

- The key `bank` is gone. The new key `banks` is a list of exactly two records, bank 1 then bank 2: `{"id", "cash", "receivable", "due_from_bank"}`. `receivable` is the sum of `outstanding` over the loans this bank holds. `due_from_bank` is what the other bank owes this bank, 0 or more (R44).
- A business record gets the key `bank`: 1 or 2, the bank it borrows from.
- A loan record gets the key `bank`: 1 or 2, the bank that gave the loan.
- `credit` of a business is now one of `good`, `watch`, `defaulted`.

## Rules

**R1, changed.** Item 2: each business starts with `bank = 1` if its id is odd and `bank = 2` if its id is even. Item 4: the opening balances are paid in this order: treasury, bank 1, bank 2, businesses by id, citizens by id. Bank 2 opens with `bank_cash * BANK2_SHARE_PCT // 100`. Bank 1 opens with the rest of `bank_cash`.

**R31, replaced. Borrowing.** Step 6. An active business takes a loan when all of these hold:

1. it has no loan,
2. its credit is `good` or `watch`,
3. `cash < WAGE * (number of its workers)`, counted at this moment, present or not,
4. the `amount` worked out below is at least `LOAN_MIN`.

The lender is the business's bank (`bank`). The other bank is the helper.

- `want = M * sum(revenue)`, where `M` is `LOAN_MULTIPLE` for credit `good` and `LOAN_MULTIPLE_WATCH` for credit `watch`.
- `help = 0` if the lender's cash is at least `want`. Otherwise `help = min(want - lender cash, max(0, helper cash - BANK_FLOOR))`.
- `amount = min(want, lender cash + help)`.

If `amount < LOAN_MIN`, nothing happens: no loan and no help. Otherwise, in this order:

1. If `help` is at least 1, the helper pays the lender `help`, reason `interbank` (R44).
2. The lender pays the business `amount`, reason `loan`.
3. The business gets a loan record: `principal = amount`, `outstanding = amount`, `installment = (amount + T - 1) // T` where `T` is `LOAN_TERM_BANK1` or `LOAN_TERM_BANK2` of the lender, `next_due = day + LOAN_PERIOD`, `missed = 0`, `bank` = the lender's id.
4. Event `loan_issued`.

A business has at most one loan at a time. The effects of one business are visible to the next (G4): a later business sees the banks' cash after the earlier loans and help. A business that defaulted in step 5 and moved to the other bank (R33) can take a loan there in step 6 of the same day, if the conditions hold.

**R32, changed. Loan payments.** `interest = outstanding * P // 100`, where `P` is `INTEREST_PCT_BANK1` or `INTEREST_PCT_BANK2` of the bank that holds the loan (the loan's `bank`). Principal and interest are paid to that bank.

**R33, changed. Missed payments and default.** The seizure (item 1) is paid to the bank that holds the loan. Item 3 is replaced: the loan record is removed. Then:

- if the business's credit is `good`: credit becomes `watch`, and the business moves to the other bank: `bank` becomes the id of the bank that did not hold this loan. Event `moved_bank`, after `loan_default`, with `building` (the business) and `amount` (the new `bank`, 1 or 2).
- if the business's credit is `watch`: credit becomes `defaulted`. It stays active and never gets a loan again. `bank` does not change.

**R34, replaced. The banks' books.** A loan is not negative cash. Each bank's `receivable` is the sum of `outstanding` over the loan records with that `bank`. No cash account except `outside` is ever below zero.

**R36, changed. Liquidation.** Item 2 closes the loan as in R33 items 1 to 3 as they are now, the change of `credit` and `bank` and the event `moved_bank` included.

**R44, new. Money between the banks.** The banks keep one position between them. Every transfer between the two banks has the reason `interbank` and moves the position: a transfer of `x` from bank 1 to bank 2 means bank 2 owes bank 1 `x` more, and a transfer from bank 2 to bank 1 means bank 2 owes bank 1 `x` less. If that goes below zero, bank 1 owes bank 2. So with `net` = (all `interbank` money sent by bank 1) minus (all `interbank` money sent by bank 2): bank 1 has `due_from_bank = max(0, net)` and bank 2 has `due_from_bank = max(0, -net)`. There is no interest between the banks.

**R45, new. Settlement between the banks.** New step 5a, after step 5 and before step 6. If one bank owes the other (the other bank's `due_from_bank` is above 0): `pay = min(amount owed, max(0, debtor cash - BANK_FLOOR))`. If `pay` is at least 1, the debtor pays the creditor `pay`, reason `interbank`.

## Order of the day

One new step. Steps 5 and 6 keep their numbers.

| Step | What | Rules | Who, in which order |
|---|---|---|---|
| 5a | Settlement between the banks | R44, R45 | at most one transfer |

## Ledger reasons

One new reason, 21 in total. In the table of section 6, "bank" now means the bank named by the rule. `opening` goes to `bank1` and `bank2`.

| Reason | From | To | Step | Rule |
|---|---|---|---|---|
| `interbank` | `bank1` or `bank2` | the other bank | 5a, 6 | R31, R45 |

## Event types

One new type, 18 in total:

| Type | `citizen` | `building` | `row`, `col` | `amount` | Step | Rule |
|---|---|---|---|---|---|---|
| `moved_bank` | | the business | | the id of its new bank | 5, 16 | R33, R36 |

## Invariants

I1 and I2 count both bank accounts. I6 is replaced and I11 is new.

- **I6. Loans add up.** For each bank, `receivable` is the sum of `outstanding` over the loan records with that `bank`. For every loan, `0 < outstanding <= principal` and `bank` is 1 or 2.
- **I11. Money between the banks.** `due_from_bank` of the two banks follows R44 from the `interbank` entries of the ledger. At most one of the two is above 0.

## Save and load

Save and load work as before, on the new state. A save file written before this change does not have to load.

## Worked example

`bank_cash` in the map file is 100000. Bank 2 opens with `100000 * 25 // 100 = 25000`, bank 1 with 75000.

Shop 6 (even id, so bank 2, credit `good`) has revenue `[0, 0, 0, 0, 0, 4000, 6000]`, no loan and less cash than its wages. On that day bank 2 holds 25000 and bank 1 holds 75000.

- `want = 3 * 10000 = 30000`. Bank 2 is 5000 short. `help = min(5000, max(0, 75000 - 20000)) = 5000`. `amount = min(30000, 25000 + 5000) = 30000`.
- Entry 1: `bank1` to `bank2`, 5000, `interbank`. Entry 2: `bank2` to `b6`, 30000, `loan`.
- Loan record: `principal` 30000, `installment = (30000 + 5) // 6 = 5000`, `bank` 2. Bank 2 now has cash 0 and `receivable` 30000. Bank 1 has `due_from_bank` 5000.

Seven days later shop 6 pays: `interest = 30000 * 2 // 100 = 600`, so 5000 `loan_principal` and 600 `loan_interest` to `bank2`. Bank 2 holds 5600, which is not above `BANK_FLOOR`, so in step 5a it pays nothing back yet.

If shop 6 later defaults on this loan: the seizure goes to `bank2`, credit becomes `watch`, `bank` becomes 1, event `loan_default`, then event `moved_bank` with amount 1. Its next loan comes from bank 1, with multiple 1 and 4 instalments at 1 percent.

`CR2-expected.json` holds, for `examples/tiny/` with seed 42, the hash after each of days 0 to 10 and the ledger, events and state after day 10.

## Tests

New visible tests are in `visible_tests/cr2/`. Visible tests that checked the replaced rules were removed from `visible_tests/`.
