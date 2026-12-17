# Input files

`City.from_files(map_path, citizens_path, seed)` reads two JSON files, both UTF-8. The tests only use valid files, as described here. The engine does not have to handle broken files.

## The map file

One JSON object with these keys.

| Key | Type | Needed | Meaning |
|---|---|---|---|
| `rows` | integer, 1 or more | yes | Number of rows |
| `cols` | integer, 1 or more | yes | Number of columns |
| `tiles` | list of `rows` strings, each `cols` characters long | yes | The map. `tiles[row][col]` is the tile at (row, col) |
| `treasury_cash` | integer, 0 or more | yes | Opening balance of the treasury, in cents |
| `bank_cash` | integer, 0 or more | yes | Opening balance of the bank |
| `shop_cash` | integer, 0 or more | yes | Opening balance of every shop not listed in `business_cash` |
| `factory_cash` | integer, 0 or more | yes | Opening balance of every factory not listed in `business_cash` |
| `business_cash` | list of `{"row", "col", "cash"}` | no | Opening balance of single shops or factories. Missing means an empty list |
| `road_condition` | list of `{"row", "col", "condition"}` | no | Starting condition of single road tiles. Missing means an empty list |

Tile characters:

| Character | Tile |
|---|---|
| `.` | empty |
| `#` | road |
| `H` | home |
| `S` | shop |
| `F` | factory |
| `P` | park |

What a valid map file promises:

- Every `business_cash` item points at a shop or factory tile, and no tile is listed twice. `cash` is an integer of 0 or more.
- Every `road_condition` item points at a road tile, and no tile is listed twice. `condition` is an integer from 1 to `ROAD_MAX`. Road tiles not listed start at `ROAD_MAX`. So every road is open at load.
- A building does not have to touch a road. A building with no open road next to it has no entrance (CITY.md, G6).

Building ids are not in the file. They come from the reading order of `tiles` (CITY.md, G3): row 0 left to right, then row 1, and so on, counting homes, shops and factories together, starting at 1.

Example: in `examples/tiny/map.json` the buildings in reading order are at (1,1), (1,2), (1,6), (3,1), (3,3), (4,4), (5,6), (6,2). So the home at (1,1) is building 1, the factory at (1,6) is building 3, and the shop at (5,6) is building 7.

## The citizens file

One JSON object with one key, `citizens`, a list of objects. The list can be in any order.

| Key | Type | Meaning |
|---|---|---|
| `id` | integer, 1 or more | Citizen id. Unique in the file |
| `home` | integer | Building id of the citizen's home |
| `cash` | integer, 0 or more | Opening balance, in cents |
| `hunger` | integer, 0 to 100 | Hunger at day 0 |

What a valid citizens file promises:

- Every `home` is the id of a home tile on the map.
- No home has more than `HOME_CAPACITY` citizens.
- The list can be empty.

Every citizen starts without a job. Jobs are taken on day 1 (CITY.md, R5).

## Seed

`seed` is an integer of 0 or more. It is not in any file. It is passed to `from_files` and kept in the state.
