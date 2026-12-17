"""The grid: entrances, paths, nearest, trips and road wear (G6, R3, R26, R27)."""

from .model import Tile, World

ROAD = "#"
EMPTY = "."
HOME = "H"
PARK = "P"

# G6.5: neighbours are looked at in the order north, east, south, west.
NEIGHBOURS = ((-1, 0), (0, 1), (1, 0), (0, -1))


def is_open_road(world: World, tile: Tile) -> bool:
    """G6.2: a road tile is open when its condition is above 0."""
    condition = world.roads.get(tile)
    return condition is not None and condition > 0


def adjacent_open_roads(world: World, tile: Tile) -> list[Tile]:
    """G6.3: tiles that share a side, kept only if they are open road."""
    row, col = tile
    return [
        (row + dr, col + dc) for dr, dc in NEIGHBOURS if is_open_road(world, (row + dr, col + dc))
    ]


def entrance(world: World, tile: Tile) -> Tile | None:
    """G6.4: the adjacent open road tile with the lowest (row, col), or none."""
    roads = adjacent_open_roads(world, tile)
    return min(roads) if roads else None


def bfs_parents(world: World, start: Tile) -> dict[Tile, Tile | None]:
    """G6.5: breadth-first search over open roads from `start`, first-in first-out.

    A tile gets a parent the first time it is seen and never again. The tree does not depend on
    where the search would stop, so one search from `start` serves every destination. It is cached
    until a road opens or closes.
    """
    cached = world.bfs_cache.get(start)
    if cached is not None:
        return cached
    parents: dict[Tile, Tile | None] = {start: None}
    queue = [start]
    head = 0
    while head < len(queue):
        row, col = queue[head]
        head += 1
        for dr, dc in NEIGHBOURS:
            neighbour = (row + dr, col + dc)
            if neighbour not in parents and is_open_road(world, neighbour):
                parents[neighbour] = (row, col)
                queue.append(neighbour)
    world.bfs_cache[start] = parents
    return parents


def path(world: World, origin: Tile, destination: Tile) -> list[Tile] | None:
    """G6.5-G6.7: the road tiles from the entrance of `origin` to the entrance of `destination`.

    `origin` and `destination` are building tiles. Returns None when there is no path.
    """
    start = entrance(world, origin)
    goal = entrance(world, destination)
    if start is None or goal is None:
        return None
    parents = bfs_parents(world, start)
    if goal not in parents:
        return None
    tiles: list[Tile] = []
    step: Tile | None = goal
    while step is not None:
        tiles.append(step)
        step = parents[step]
    tiles.reverse()
    return tiles


def path_length(tiles: list[Tile]) -> int:
    """G6.6: the number of tiles minus 1."""
    return len(tiles) - 1


def nearest(world: World, origin: Tile, candidates: list[tuple[int, Tile]]) -> int | None:
    """G6.8: the candidate id with the shortest path from `origin`, ties to the lowest id.

    Candidates without a path are skipped. Returns None when no candidate is left.
    """
    best: tuple[int, int] | None = None
    for candidate_id, candidate_tile in candidates:
        tiles = path(world, origin, candidate_tile)
        if tiles is None:
            continue
        key = (path_length(tiles), candidate_id)
        if best is None or key < best:
            best = key
    return None if best is None else best[1]


def make_trip(world: World, tiles: list[Tile]) -> None:
    """G6.9: a trip uses every tile on the path once, both ends included."""
    for tile in tiles:
        world.trips[tile] = world.trips.get(tile, 0) + 1


def set_road_condition(world: World, tile: Tile, condition: int) -> None:
    """Change a road and forget cached paths (G6.10: roads change only in steps 17 and 18)."""
    world.roads[tile] = condition
    world.bfs_cache.clear()


def wear_roads(world: World) -> None:
    """R26, step 17: every open road tile loses 1 condition per trip that used it today."""
    for tile in sorted(world.roads):
        trips = world.trips.get(tile, 0)
        if trips == 0 or not is_open_road(world, tile):
            continue
        condition = max(0, world.roads[tile] - trips)
        set_road_condition(world, tile, condition)
        if condition == 0:
            row, col = tile
            world.events.add(world.day, "road_closed", row=row, col=col)


def manhattan(a: Tile, b: Tile) -> int:
    """R24: the park distance ignores roads."""
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def park_near(world: World, tile: Tile, radius: int) -> bool:
    """R24: is a park tile within `radius` of `tile`?"""
    for row in range(world.rows):
        for col in range(world.cols):
            if world.tiles[row][col] == PARK and manhattan(tile, (row, col)) <= radius:
                return True
    return False
