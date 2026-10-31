"""Tile maps written as text, and boxes that move through them without passing walls.

Pure Python (no pygame), so a game's rules built on it can be unit tested.

A map file is an optional header of `key = value` lines, a blank line, then the grid,
one character per tile. What each character means is up to the game:

    name = Meadow
    theme = grass

    ..........
    ..P....c..
    ##########

Movement: `move(box, dx, dy, tile, solid, one_way=...)` slides an axis-aligned box and stops
it at solid tiles. `one_way` tiles (platforms you jump up through) only stop a box that
lands on them from above. Keep each call's movement under one tile (take substeps).
"""

import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass

EMPTY = "."
EPSILON = 1e-6  # a box touching a tile's edge is not inside it

TileTest = Callable[[int, int], bool]  # (col, row) -> bool


@dataclass(frozen=True)
class TileMap:
    rows: tuple[str, ...]  # all the same width, padded with EMPTY
    header: dict[str, str]

    @classmethod
    def parse(cls, source: str) -> "TileMap":
        lines = source.splitlines()
        header: dict[str, str] = {}
        while lines and " = " in lines[0]:  # grids have no spaces, so this can't be a row
            key, _, value = lines.pop(0).partition(" = ")
            header[key.strip()] = value.strip()
        grid = [line.rstrip() for line in lines]
        while grid and not grid[0]:
            grid.pop(0)
        while grid and not grid[-1]:
            grid.pop()
        if not grid:
            raise ValueError("map has no rows")
        width = max(len(row) for row in grid)
        return cls(tuple(row.ljust(width, EMPTY) for row in grid), header)

    @property
    def width(self) -> int:
        return len(self.rows[0])

    @property
    def height(self) -> int:
        return len(self.rows)

    def at(self, col: int, row: int) -> str:
        """The tile at (col, row); EMPTY outside the map."""
        if 0 <= row < self.height and 0 <= col < self.width:
            return self.rows[row][col]
        return EMPTY

    def find(self, chars: str) -> Iterator[tuple[int, int, str]]:
        """(col, row, char) of every tile whose char is in `chars`, in reading order."""
        for row, line in enumerate(self.rows):
            for col, char in enumerate(line):
                if char in chars:
                    yield col, row, char


@dataclass
class Box:
    """An axis-aligned rectangle in pixels: (x, y) is the top-left corner."""

    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def center(self) -> tuple[float, float]:
        return self.x + self.w / 2, self.y + self.h / 2

    def overlaps(self, other: "Box") -> bool:
        return (
            self.x < other.right
            and other.x < self.right
            and self.y < other.bottom
            and other.y < self.bottom
        )

    def tiles(self, tile: float) -> Iterator[tuple[int, int]]:
        """(col, row) of every tile this box covers."""
        for row in _span(self.y, self.bottom, tile):
            for col in _span(self.x, self.right, tile):
                yield col, row


@dataclass
class Contacts:
    """Which sides of a box hit something during a `move`."""

    left: bool = False
    right: bool = False
    up: bool = False
    down: bool = False


def move(
    box: Box,
    dx: float,
    dy: float,
    tile: float,
    solid: TileTest,
    *,
    one_way: TileTest | None = None,
) -> Contacts:
    """Move `box` by (dx, dy), x first then y, stopping flush against solid tiles."""
    hit = Contacts()
    if dx:
        box.x += dx
        rows = _span(box.y, box.bottom, tile)
        if dx > 0:
            col = math.floor((box.right - EPSILON) / tile)
            if any(solid(col, row) for row in rows):
                box.x, hit.right = col * tile - box.w, True
        else:
            col = math.floor(box.x / tile)
            if any(solid(col, row) for row in rows):
                box.x, hit.left = (col + 1) * tile, True
    if dy:
        was_above = box.bottom
        box.y += dy
        cols = _span(box.x, box.right, tile)
        if dy > 0:
            row = math.floor((box.bottom - EPSILON) / tile)
            lands_on_top = was_above <= row * tile + EPSILON
            if any(
                solid(col, row) or (one_way is not None and lands_on_top and one_way(col, row))
                for col in cols
            ):
                box.y, hit.down = row * tile - box.h, True
        else:
            row = math.floor(box.y / tile)
            if any(solid(col, row) for col in cols):
                box.y, hit.up = (row + 1) * tile, True
    return hit


def _span(start: float, end: float, tile: float) -> range:
    """Tile indices covered by the pixel range [start, end)."""
    return range(math.floor(start / tile), math.floor((end - EPSILON) / tile) + 1)
