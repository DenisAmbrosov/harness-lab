# Interface

How other code drives the city. Everything else is up to you.

## Package

A Python package named `city`, importable from the root of the repository (`import city`). Python 3.11 or newer, standard library only. It has one class, `city.City`.

| Call | What it does |
|---|---|
| `City.from_files(map_path, citizens_path, seed)` | Class method. Reads the map file and the citizens file below and returns a new city at day 0. `seed` is an `int` of 0 or more. The paths are `str` or `os.PathLike` |
| `city.step(days=1)` | Runs `days` whole days. `days` is an `int` of 0 or more. Returns `None` |
| `city.state()` | Returns the current state as a new dict (below). Changing the returned dict does not change the city |
| `city.save(path)` | Writes the city to a file at `path` |
| `City.load(path)` | Class method. Reads a file written by `save` and returns the city it holds |

## State

`state()` returns a dict that `json.dumps` can write. It has at least these keys. You can add any others.

| Key | Content |
|---|---|
| `day` | The current day: 0 after `from_files`, then 1 more per day run |
| `seed` | The seed given to `from_files` |
| `homes` | One record per home: `{"id", ...}` |
| `businesses` | One record per shop and factory: `{"id", "type", "cash", ...}`. `type` is `"shop"` or `"factory"` |
| `citizens` | One record per citizen: `{"id", "home", "job", "cash", ...}`. `home` is the id of a home or `null`, `job` is the id of a business or `null` |
| `treasury` | `{"cash", ...}` |
| `banks` | One record per bank: `{"id", "cash", ...}` |
| `outside` | `{"cash"}`: the world outside the city. Money that leaves the city is added here, money that comes in from outside is taken from here, so it can go below zero |

Money is in whole cents. Every amount of money in the city is the integer `cash` of one of these records.

Homes, shops and factories are buildings. Their ids are 1, 2, 3, ... in reading order of the map: row 0 left to right, then row 1, and so on, counting homes, shops and factories together. Citizen ids come from the citizens file.

## The map file

One JSON object, UTF-8. The main map is `maps/main/map.json`.

| Key | Type | Meaning |
|---|---|---|
| `rows`, `cols` | integer, 1 or more | Size of the grid |
| `tiles` | list of `rows` strings, each `cols` characters | `tiles[row][col]` is the tile at (row, col), row 0 at the top |
| `treasury_cash` | integer, 0 or more | Opening cash of the treasury, in cents |
| `bank_cash` | integer, 0 or more | Opening cash of the banks, all together |
| `shop_cash` | integer, 0 or more | Opening cash of every shop not listed in `business_cash` |
| `factory_cash` | integer, 0 or more | Opening cash of every factory not listed in `business_cash` |
| `business_cash` | list of `{"row", "col", "cash"}`, optional | Opening cash of single shops or factories |
| `road_condition` | list of `{"row", "col", "condition"}`, optional | Starting condition of single road tiles, from 1 to 1000. Roads not listed start at 1000, as good as new |

Tiles: `.` empty, `#` road, `H` home, `S` shop, `F` factory, `P` park.

## The citizens file

One JSON object, UTF-8, with one key `citizens`: a list of `{"id", "home", "cash", "hunger"}`. The main map's is `maps/main/citizens.json`.

| Key | Type | Meaning |
|---|---|---|
| `id` | integer, 1 or more | Unique in the file |
| `home` | integer | Id of the citizen's home |
| `cash` | integer, 0 or more | Opening cash, in cents |
| `hunger` | integer, 0 to 100 | How hungry the citizen is at day 0 |
