import pytest

from pigames.engine.tilemap import Box, TileMap, move

T = 10  # tile size for these tests

MAP = TileMap.parse(
    """\
name = Test
theme = grass

......
..==..
#....#
######"""
)


def solid(col: int, row: int) -> bool:
    return MAP.at(col, row) == "#"


def one_way(col: int, row: int) -> bool:
    return MAP.at(col, row) == "="


def test_parse_reads_header_and_pads_rows() -> None:
    level = TileMap.parse("a = 1\nb = two words\n\n..\n....\n")
    assert level.header == {"a": "1", "b": "two words"}
    assert level.rows == ("....", "....")  # padded to the widest row


def test_parse_without_header_keeps_platform_rows() -> None:
    level = TileMap.parse("===\n###")
    assert level.header == {}
    assert level.rows == ("===", "###")


def test_at_is_empty_outside_and_find_reads_in_order() -> None:
    assert MAP.at(-1, 0) == MAP.at(0, 99) == "."
    assert list(MAP.find("=")) == [(2, 1, "="), (3, 1, "=")]


def test_box_lands_on_the_floor() -> None:
    box = Box(12, 20, 6, 8)
    hit = move(box, 0, 9, T, solid)
    assert hit.down
    assert box.bottom == 30


def test_box_stops_at_walls_both_ways() -> None:
    box = Box(41, 22, 6, 6)
    assert move(box, 5, 0, T, solid).right
    assert box.right == 50
    box = Box(13, 22, 6, 6)
    assert move(box, -5, 0, T, solid).left
    assert box.x == 10


def test_box_bumps_its_head() -> None:
    ceiling = TileMap.parse("#\n.\n.")
    box = Box(1, 12, 6, 6)
    assert move(box, 0, -5, T, lambda c, r: ceiling.at(c, r) == "#").up
    assert box.y == 10


def test_one_way_platform_catches_from_above_only() -> None:
    falling = Box(22, 2, 6, 6)
    assert move(falling, 0, 5, T, solid, one_way=one_way).down
    assert falling.bottom == 10
    rising = Box(22, 12, 6, 6)
    assert not move(rising, 0, -5, T, solid, one_way=one_way).up
    inside = Box(22, 6, 6, 6)  # already part-way through: keeps going
    assert not move(inside, 0, 2, T, solid, one_way=one_way).down


def test_touching_edges_do_not_count() -> None:
    a, b = Box(0, 0, 10, 10), Box(10, 0, 10, 10)
    assert not a.overlaps(b)
    assert list(Box(10, 10, 10, 10).tiles(T)) == [(1, 1)]


@pytest.mark.parametrize("source", ["", "\n\n", "a = 1\n\n"])
def test_empty_map_is_an_error(source: str) -> None:
    with pytest.raises(ValueError):
        TileMap.parse(source)
