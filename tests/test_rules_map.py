"""G3, G6, R1 and R26: ids, entrances, paths, nearest, trips and road wear."""

from city.citymap import (
    entrance,
    make_trip,
    nearest,
    path,
    path_length,
    set_road_condition,
    wear_roads,
)
from city.constants import ROAD_MAX
from city_builders import SMALL_MAP, build, event_types

# Two equally short routes from (1,1) to (3,3): east-first and south-first.
RING = [
    ".H...",
    ".###.",
    ".#.#.",
    ".###.",
    "...S.",
]


def test_buildings_get_ids_in_reading_order() -> None:  # G3
    world = build(SMALL_MAP)
    assert world.homes == {1: (0, 0), 4: (2, 2)}
    assert sorted(world.businesses) == [2, 3]
    assert world.next_building_id == 5


def test_entrance_is_lowest_adjacent_open_road() -> None:  # G6.4
    world = build(["#H#", ".#."])
    assert entrance(world, (0, 1)) == (0, 0)
    set_road_condition(world, (0, 0), 0)  # closed roads are not entrances (R27)
    assert entrance(world, (0, 1)) == (0, 2)


def test_building_without_road_has_no_entrance_and_no_path() -> None:  # G6.7
    world = build(["H.S", "..#"])
    assert entrance(world, (0, 0)) is None
    assert path(world, (0, 0), (0, 2)) is None


def test_same_entrance_gives_length_zero() -> None:  # G6.6
    world = build(SMALL_MAP)
    tiles = path(world, (0, 0), (0, 2))
    assert tiles == [(0, 1)]
    assert tiles is not None and path_length(tiles) == 0


def test_bfs_looks_north_east_south_west() -> None:  # G6.5
    world = build(RING)
    assert path(world, (0, 1), (4, 3)) == [(1, 1), (1, 2), (1, 3), (2, 3), (3, 3)]


def test_paths_go_around_closed_roads() -> None:  # R27
    world = build(RING, road_condition=[{"row": 1, "col": 2, "condition": 1}])
    set_road_condition(world, (1, 2), 0)
    assert path(world, (0, 1), (4, 3)) == [(1, 1), (2, 1), (3, 1), (3, 2), (3, 3)]


def test_nearest_breaks_ties_by_lowest_id() -> None:  # G6.8
    world = build(SMALL_MAP)
    # From home 4, shop 2 and factory 3 are both reachable; factory 3 is at length 0.
    assert nearest(world, (2, 2), [(2, (0, 2)), (3, (2, 0))]) == 3
    # Equal lengths: the lower id wins whatever the list order.
    assert nearest(world, (0, 0), [(9, (2, 0)), (3, (2, 0))]) == 3


def test_nearest_skips_candidates_without_path() -> None:  # G6.8
    world = build(["H#S", "..F"])
    assert nearest(world, (0, 0), [(3, (1, 2))]) is None


def test_road_condition_from_file_or_max() -> None:  # R1.1
    world = build(SMALL_MAP, road_condition=[{"row": 1, "col": 1, "condition": 7}])
    assert world.roads == {(0, 1): ROAD_MAX, (1, 1): 7, (2, 1): ROAD_MAX}


def test_wear_takes_one_per_trip_and_closes_at_zero() -> None:  # R26
    world = build(SMALL_MAP, road_condition=[{"row": 1, "col": 1, "condition": 2}])
    tiles = path(world, (0, 0), (2, 0))
    assert tiles == [(0, 1), (1, 1), (2, 1)]
    for _ in range(3):
        make_trip(world, tiles)
    wear_roads(world)
    assert world.roads[(0, 1)] == ROAD_MAX - 3
    assert world.roads[(1, 1)] == 0
    assert event_types(world) == ["road_closed"]
    assert world.events.entries[0]["row"] == 1 and world.events.entries[0]["col"] == 1
    assert path(world, (0, 0), (2, 0)) is None
