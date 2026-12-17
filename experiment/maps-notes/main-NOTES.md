# Main map: what it is built to show

`map.json` is the 24x24 city. `citizens.json` has 83 citizens. There are 27 homes (108 places), 8 shops and 5 factories (46 job places).

The map has three parts:

- **West town**, columns 1 to 10: most homes, 5 shops, 3 factories.
- **East town**, columns 14 to 22: 7 homes, 2 shops, 1 factory. Its only link to the west is the bridge, the three road tiles (12,11), (12,12), (12,13).
- **The hamlet**, row 1, columns 17 to 20: shop 1, homes 2 and 3, factory 4, at the end of the long road in row 2.

Design choices and the event each one aims at. All of them should happen within 30 days, for any seed.

| Choice in the files | Aims at | Expected day |
|---|---|---|
| Shop 18 at (8,20) opens with 1000 cents. It has customers, so it has revenue on day 1 and cash below its wage bill on day 2 | A loan (R31) | 2 |
| The three bridge tiles start at condition 6. The treasury starts at 0 and pays benefits before repairs, so it cannot repair before the first rent day | A road closure (R26), then repairs from day 7 (R28) | 2 to 6 |
| Shop 1 at (1,17) opens with 0 cents. It can never buy stock, so it never sells, never has revenue and never gets a loan | A bankruptcy after 14 days with zero cash (R35, R36) | 14 |
| Citizens 1 and 2 live next to shop 1, take its two jobs on day 1 and are never paid. They start with less than one rent | Two missed rents and an eviction (R22) | 14 |
| The same two citizens are then homeless and unhappy every day | A departure (R37) | 20 |

Other things the map makes likely, with less control:

- Factory 4 at (1,20) opens with 3000 cents and is far from every shop. It sells only when nearer factories are empty. A loan, missed payments, a default and a second bankruptcy are likely around days 7 to 30.
- Citizens 3 to 8 work at factory 4 and start poor. More evictions are likely on day 28.
- The city has 46 job places for 83 citizens. The jobless live on benefits, which drain the treasury in the first week.
- Arrivals are likely from day 1. A new home is likely once free places fall below 5 percent.

These expectations come from a hand-run of the rules. They are checked against the reference engine and corrected here if they turn out wrong.
