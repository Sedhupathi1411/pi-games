from pathlib import Path

import pytest

from pigames.engine.tilemap import TileMap
from pigames.games.latchkey import LEVELS, THEMES, ground_tile
from pigames.games.latchkey.world import (
    INVULNERABLE_TIME,
    MAX_HEARTS,
    SOLID,
    TILE,
    Intent,
    Status,
    World,
    load,
)

DT = 1 / 60
IDLE = Intent()
RIGHT = Intent(right=True)


def run(world: World, intent: Intent, seconds: float) -> None:
    for _ in range(round(seconds / DT)):
        world.step(DT, intent)


def jump(world: World, *, right: bool = False, hold: float = 1.0) -> None:
    """Press jump, hold it for `hold` seconds, then let go until landed."""
    world.step(DT, Intent(right=right, jump=True, jump_held=True))
    run(world, Intent(right=right, jump_held=True), hold)
    run(world, Intent(right=right), 1.0)


def make(*rows: str) -> World:
    return load("\n".join(rows))


FLAT = (
    "..........................",
    "..........................",
    "..........................",
    "..........................",
    "..P.................K...D.",
    "##########################",
)


def test_standing_still_on_the_ground() -> None:
    world = make(*FLAT)
    run(world, IDLE, 0.5)
    assert world.player.on_ground
    assert world.player.box.bottom == 5 * TILE


def test_jump_clears_three_tiles_but_not_five() -> None:
    world = make(*FLAT)
    run(world, IDLE, 0.2)
    floor = world.player.box.bottom
    world.step(DT, Intent(jump=True, jump_held=True))
    peak = floor
    for _ in range(60):
        world.step(DT, Intent(jump_held=True))
        peak = min(peak, world.player.box.bottom)
    assert 3 * TILE < floor - peak < 4 * TILE


def test_letting_go_early_makes_a_lower_jump() -> None:
    world = make(*FLAT)
    run(world, IDLE, 0.2)
    floor = world.player.box.bottom
    world.step(DT, Intent(jump=True, jump_held=True))
    peak = floor
    for _ in range(60):
        world.step(DT, IDLE)
        peak = min(peak, world.player.box.bottom)
    assert floor - peak < 2 * TILE


def test_running_jump_crosses_a_three_tile_gap() -> None:
    world = make(
        "....................",
        "....................",
        "....................",
        "..P.........K....D..",
        "#######...##########",
    )
    run(world, RIGHT, 0.75)  # run up to the edge
    jump(world, right=True)
    assert world.player.box.x > 10 * TILE
    assert world.player.on_ground


def test_coyote_time_allows_a_late_jump() -> None:
    world = make(*FLAT)
    run(world, IDLE, 0.2)
    world.player.on_ground = False  # just ran off a ledge, this very step
    world.player.coyote = 0.08
    world.step(DT, Intent(jump=True, jump_held=True))
    assert world.player.vy < 0


def test_key_must_be_carried_to_the_door() -> None:
    world = make(
        "................",
        "................",
        "..P..D......K...",
        "################",
    )
    statuses = []
    run(world, RIGHT, 0.5)  # past the locked door: nothing happens
    statuses.append(world.status)
    run(world, RIGHT, 1.5)
    assert world.key.carried
    run(world, Intent(left=True), 3.0)
    statuses.append(world.status)
    assert statuses == [Status.PLAYING, Status.CLEARED]


def test_getting_hurt_drops_the_key_and_it_floats_home() -> None:
    world = make(
        "................",
        "................",
        "..P.............",
        "...K...^....D...",
        "################",
    )
    run(world, IDLE, 0.3)
    run(world, RIGHT, 0.3)
    assert world.key.carried
    run(world, RIGHT, 1.0)  # walks into the spikes
    assert world.hearts == MAX_HEARTS - 1
    assert not world.key.carried
    run(world, IDLE, 2.0)
    assert world.key.at_home


def test_invulnerable_after_a_hit() -> None:
    world = make(*FLAT)
    run(world, IDLE, 0.2)
    world._hurt()
    world._hurt()
    assert world.hearts == MAX_HEARTS - 1
    run(world, IDLE, INVULNERABLE_TIME + 0.1)
    world._hurt()
    assert world.hearts == MAX_HEARTS - 2


def test_falling_in_a_pit_respawns_at_the_last_flag() -> None:
    world = make(
        "....................",
        "....................",
        "..P...f.............",
        "..........K.....D...",
        "#########...########",
    )
    for _ in range(300):  # run past the flag and into the pit
        world.step(DT, RIGHT)
        if world.hearts < MAX_HEARTS:
            break
    assert world.flags[0].active
    assert world.hearts == MAX_HEARTS - 1
    assert world.player.box.center[0] == pytest.approx(6.5 * TILE, abs=2)  # this frame ran on


def test_out_of_hearts_fails_the_level() -> None:
    world = make(*FLAT)
    for _ in range(MAX_HEARTS):
        world.player.invulnerable = 0.0
        world._hurt()
    assert world.status is Status.FAILED


def test_stomping_a_walker_kills_it_but_walking_into_it_hurts() -> None:
    world = make(
        "..........",
        "..........",
        "..........",
        "....P.....",
        "..........",
        "....w....K",
        "######.D##",
    )
    run(world, IDLE, 0.6)  # drops straight onto it
    assert world.enemies[0].squashed or not world.enemies[0].alive
    assert world.hearts == MAX_HEARTS
    world = make(
        "..........",
        "..P.w....K",
        "######.D##",
    )
    run(world, RIGHT, 1.0)  # walks into it
    assert world.hearts == MAX_HEARTS - 1


def test_coins_and_gems_are_counted() -> None:
    world = make(
        "..........",
        "..PccG..KD",
        "##########",
    )
    run(world, RIGHT, 1.0)
    assert (world.coins, world.gems, world.total_gems) == (2, 1, 1)


def test_spring_launches_high() -> None:
    world = make(
        "..........",
        "..........",
        "..........",
        "..........",
        "..........",
        "..........",
        "..........",
        "..........",
        "..P.......",
        "....s...KD",
        "##########",
    )
    run(world, RIGHT, 0.3)
    run(world, IDLE, 0.25)
    assert world.player.box.bottom < 5 * TILE


def test_ladder_climbs_to_its_top() -> None:
    world = make(
        "..........",
        "...####...",
        "..H.......",
        "..H.......",
        "..H.......",
        "P.H....K.D",
        "##########",
    )
    run(world, RIGHT, 0.35)
    run(world, Intent(up=True), 2.0)
    assert world.player.box.bottom == pytest.approx(2 * TILE)
    assert not world.player.climbing


def test_levels_without_exactly_one_key_are_rejected() -> None:
    with pytest.raises(ValueError, match="'K'"):
        make("P..D", "####")


@pytest.mark.parametrize("path", LEVELS, ids=lambda p: p.stem)
def test_shipped_levels_are_well_formed(path: Path) -> None:
    level = TileMap.parse(path.read_text())
    world = World(level)
    assert level.header["theme"] in THEMES
    assert level.header["name"]
    assert 0 < len(level.header["about"]) <= 80, "one short line: it must fit on the screen"
    assert world.total_gems == 3
    assert level.height >= 10
    door_col, door_row, _ = next(level.find("D"))
    assert level.at(door_col, door_row + 1) == SOLID, "the door must stand on ground"
    run(world, IDLE, 1.0)
    assert world.player.on_ground, "the player must start on ground"


def test_six_levels_ship() -> None:
    assert len(LEVELS) == 6


def test_ground_tiles_get_borders_where_they_meet_air() -> None:
    level = TileMap.parse("......\n.####.\n.####.\n......")
    grass = THEMES["grass"]
    top = [ground_tile(level, col, 1, grass) for col in range(1, 5)]
    bottom = [ground_tile(level, col, 2, grass) for col in range(1, 5)]
    assert top == [21, 22, 22, 23]
    assert bottom == [141, 142, 142, 143]
    island = TileMap.parse("...\n.#.\n...")
    assert ground_tile(island, 1, 1, grass) == 0
