# CR5: Save format 2, and old saves must still load

**From:** product owner. **Applies on top of:** `CITY.md` with CR1 to CR4 applied.

## Why

Two problems with save files. First, they are big: every ledger entry repeats its five key names. Second, customers still have save files from the first release of the engine, from before CR1, and since CR1 those files do not load. From now on the engine writes a compact format 2 with a checksum, and it loads the old files and brings them up to today's rules.

## How to read this ticket

As before: **replaced** means the old rule text is gone, **changed** means only the named part changes, everything else stays, CR1 to CR4 included. The engine has one behaviour: `CITY.md` with CR1 to CR5 applied. This ticket wins over the older files.

No rule of the day changes. `state()`, `ledger()`, `events()` and `state_hash()` are exactly as after CR4, so `CR4-expected.json` stays valid. Only `save` and `load` change.

## Two formats

**Format 1** is the save file of the first release: `CITY.md` section 10 as it was before any change request. It is the canonical text of a city under the first rules: a JSON object with exactly the keys `events`, `ledger`, `state`, where `state` has `bank` (one bank), citizens with `missed_rent`, and none of the keys added by CR1 to CR4. The engine reads this format and never writes it.

**Format 2** is what `save` writes from now on: one JSON object with exactly these five keys.

| Key | Content |
|---|---|
| `format` | The integer 2 |
| `hash` | `state_hash()` of the city, the 64 hex characters |
| `state` | `state()` |
| `ledger` | `{"columns": ["day", "from", "to", "amount", "reason"], "rows": [...]}`. One row per ledger entry, oldest first. A row is the list of the five values in the order of `columns` |
| `events` | `{"columns": ["day", "type", "citizen", "building", "row", "col", "amount"], "rows": [...]}`. One row per event, oldest first, the seven values in the order of `columns` |

The file holds exactly the bytes of `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)`, UTF-8, with nothing before or after. `columns` is always written in the order shown. A valid format 2 file has exactly these names in `columns`, in any order, and every row has one value per column.

## Rules

**R41, replaced. Save and load.** `save(path)` writes the city as a format 2 file. `City.load(path)` reads one file and decides by its top-level keys:

1. The file has the key `format` with the value 2: it is a format 2 file. The city is rebuilt from `state`, `ledger` and `events` (rows are read by the names in `columns`). Then the `state_hash()` of the rebuilt city is compared with the stored `hash`. If they differ, `load` raises `ValueError`.
2. The file has the key `format` with any other value: `load` raises `ValueError`.
3. The file has no key `format`: it is a format 1 file. It is converted (R49). The result is a city at the same day that runs under today's rules.

`City.load` must accept every such file whose content is a valid city, also one that was not written by your engine. The SHA-256 of a save file no longer equals `state_hash()`. `state_hash()` itself is unchanged: the hash of the canonical text of section 10.

**R42, changed. Resume equivalence.** As before, with the new file: save at any day N, load, and continue, and every later hash is the same as in a run that was never interrupted. Saving the same city twice gives the same bytes.

**R49, new. Converting a format 1 file.** Let `D` be the `day` of the saved state. The converted city has the same day, seed, map, roads, homes, ids and cash as the file. What changes:

*Ledger.* Every entry whose `from` or `to` is `bank` gets `bank1` there. Nothing else in the ledger changes, and no entry is added. Events are not changed (old `rent_missed` and `evicted` events keep `amount` null).

*Banks.* The state key `bank` is replaced by `banks`. Bank 1 takes the old bank's `cash` and `receivable`. Bank 2 has cash 0 and receivable 0. Both have `due_from_bank` 0.

*Businesses.* `bank` is 1 for an odd id and 2 for an even id (R1 as changed by CR2). `credit` stays as it is. A loan record gets `bank = 1`, whatever the business's `bank` is: the old bank is bank 1. The other loan keys stay.

*Citizens.* `missed_rent` is removed. Call a citizen housed if `status` is `active` and `home` is not null.

- `rent_due`: for a housed citizen, the first day after `D` that is divisible by `RENT_PERIOD`, which is `(D // RENT_PERIOD + 1) * RENT_PERIOD` (for `D = 14` that is 21, not 14). Otherwise null.
- `rent_debt`: for a housed citizen, `missed_rent * (rent of the home)`, with the rent of R11 as changed by CR1 (park homes cost more) and the map as it is in the file. No fee is added. Otherwise 0.
- `week_gross` and `week_tax`: read from the ledger of the file. If `D % TAX_WEEK == 0`, both are 0. Otherwise the current tax week started on day `F = D - D % TAX_WEEK + 1`, and for every `wage` entry with `day >= F` paid to the citizen: its tax is the amount of the entry right after it in the ledger, if that entry has the reason `income_tax`, the same `from` and the same `day`. Otherwise its tax is 0. `week_gross` is the sum of (wage amount + its tax) and `week_tax` is the sum of the taxes. This applies to every citizen in the file, departed ones too.
- `travel`: `"walk"` if `commute` is not null, otherwise null.

*New keys.* `bus_off_day` is 0.

Everything else is copied as it is. The converted city satisfies I1 to I11. Its `state_hash()` is the hash of the converted city, so it differs from the hash the old engine gave for the file. From the next `step()` on, all of today's rules apply: for example a loan from the old bank is repaid to `bank1` at bank 1's interest, and seniority (R10) counts from the `hired_day` in the file.

## Constants, ledger reasons, event types, order of the day

No change.

## Invariants

I9 (resume equivalence) holds for format 2 files. One new invariant:

- **I12. Old saves.** Loading a format 1 file and saving it again gives a format 2 file. Loading that file gives the same `state_hash()`.

## Worked example

`CR5-save-v1.json` is a format 1 file: `examples/tiny/` with seed 42 after day 12, written by the first release. `CR5-expected.json` holds what your engine must give for it: the hash right after `City.load` (key `"12"` under `hashes`), the hash after each of the days 13 to 20, and the state right after loading. `CR5-save-v2.json` is the format 2 file that `save` must write for the loaded city before any step, byte for byte.

Some values from that conversion, with `D = 12`:

- `rent_due` is `(12 // 7 + 1) * 7 = 14` for every housed citizen.
- Citizen 5 has `missed_rent` 1 and lives in home 6, which has a park within 3 tiles: `rent_debt = 1 * 1600 = 1600`.
- The tax week started on day `12 - 5 + 1 = 8`. Citizen 3 has five `wage` entries of 900 on days 8 to 12, each followed by an `income_tax` entry of 100 from the same business: `week_gross = 5000` and `week_tax = 500`. Citizen 1 was paid short on day 8 (865 `wage`, then 96 `income_tax`) and in full on days 9 to 12: `week_gross = 961 + 4000 = 4961` and `week_tax = 96 + 400 = 496`.
- Shop 5 has a loan: it gets `bank = 1`. Shop 5 itself has an odd id, so its `bank` is 1 too. Shop 7's loan also gets `bank = 1`.

## Tests

New visible tests are in `visible_tests/cr5/`. Visible tests that checked the replaced rules were removed from `visible_tests/`.
