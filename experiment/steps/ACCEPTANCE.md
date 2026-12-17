# Acceptance checks for the vague brief

The product owner's hidden test of "a working city" (spec_vague/BRIEF.md). Never shown to agents. `uv run python tools/score_acceptance.py PATH --name NAME` writes `runs/<name>/score_acceptance.json`. Main map, seeds 1-5, 365 days, read through the interface only. Fixed before any vague-ladder rerun (V2-V6).

## Checks

| Check | Brief wording | Passes when | Reference (seeds 1-5) | Run 34 |
|---|---|---|---|---|
| tax_weekly | "a treasury that collects taxes", rent "every week" | treasury cash rises on some day in at least 90% of the 52 weeks | 52/52 on every seed | 6/52, fail |
| treasury_pays | "pays for road repairs and new homes" | treasury cash falls on some day in each quarter | 4/4 on every seed | 0/4, fail |
| banks_lend | "two banks lend to businesses" | at least 2 banks, each one's cash falls on some day | lent $1,412-4,865 per bank per year | bank 2 never lends, fail |
| loans_repaid | "expect to be paid back" | each bank's cash rises on some day after its first fall | 9-30 repayment days per bank | bank 2 never, fail |
| jobs_remain | citizens "work in the shops and factories" | employed at day 365 at least 10% of the first week's peak | 17%, 17%, 39%, 17%, 17% (8-18 of 46) | 16% (10 of 62), pass |
| money_stays | "money must never appear from nowhere or disappear" | money inside the city (all `cash` but `outside`) at day 365 at least 40% of day 0 | 0.63, 0.72, 0.64, 0.63, 0.54 | 0.59, pass |

Reference: 30/30. Run 34 (Haiku, naive loop): 10/30, all five seeds identical.

## Suggested checks dropped or changed, with reasons

Our reference engine at CITY_STAGE 6 does not keep a stable economy for a year either. Seed 1, day 365: 8 employed of 46 at the peak, 11 of 13 businesses bankrupt, 94 of 127 citizens with no home (they departed), money inside 63% of day 0. Same shape on all seeds and at every stage 1-6. The brief itself names eviction and bankruptcy as features. So:

- **Employment at least half of day 0**: the reference keeps 17-39%. Lowered to 10% of the first week's peak (day 0 has no jobs in the reference, it hires on day 1).
- **Homeless at most 10%**: dropped. The interface cannot tell a citizen who left the city from one on the street (both have `home` null); the reference shows 69-82%. Reported, not scored.
- **Half the businesses still operating**: dropped. The interface has no business status; counted as businesses with an employee, the reference ends with 2-5 of 13. Reported, not scored.
- **Money inside at least 50%**: the reference ends at 54% on seed 5, no clear margin. Lowered to 40%.
- **Positive weekly tax**: tax income cannot be read apart from other treasury income; the brief names taxes as the treasury's only income, so a rise in the treasury's cash stands for it.

What this means for run 34: its "collapse" (jobs, homes, businesses, money) is what our own reference does over a year. What it fails is the brief's public finance and second bank: almost no tax, a treasury that never pays for anything, one bank never used.
