import math
from pathlib import Path

import pytest

from pigames.engine.tilemap import TileMap
from pigames.games.broadside import LEVELS
from pigames.games.broadside.world import (
    BALL_LIFE,
    CREW_REPAIR,
    END_DELAY,
    FORT_HULL,
    NO_INPUT,
    RAM_DAMAGE,
    SPECS,
    TILE,
    Crew,
    Intent,
    Ship,
    Status,
    World,
    islands,
    off_beam,
    turn_toward,
)

DT = 1 / 60


def world(rows: str, heading: str = "e") -> World:
    """A test sea. With no enemy the level would count as won at once, so unless the test
    sets its own, a sloop sleeps far outside the map."""
    w = World(TileMap.parse(f"heading = {heading}\n\n" + rows))
    w.enemies = [Ship("sloop", -5000, -5000, 0.0)]
    return w


def run(w: World, seconds: float, intent: Intent = NO_INPUT) -> None:
    for _ in range(round(seconds / DT)):
        w.step(DT, intent)


OPEN_SEA = "\n".join(["." * 30] * 7 + ["." * 14 + "P" + "." * 15] + ["." * 30] * 7)


# --- islands --------------------------------------------------------------------


def test_islands_are_rectangles_and_know_their_grass() -> None:
    level = TileMap.parse("......\n.##...\n.#t.%%\n....%%\n")
    found = sorted(islands(level), key=lambda i: i.col)
    assert [(i.col, i.row, i.w, i.h, i.grassy) for i in found] == [
        (1, 1, 2, 2, False),
        (4, 2, 2, 2, True),
    ]


@pytest.mark.parametrize("rows", ["##.\n#..\n", "###\n...\n", ".#.\n.#.\n"])
def test_islands_reject_shapes_the_art_cannot_draw(rows: str) -> None:
    with pytest.raises(ValueError, match="rectangle"):
        islands(TileMap.parse(rows))


# --- every shipped level ---------------------------------------------------------


def water_reachable_from(w: World, col: int, row: int) -> set[tuple[int, int]]:
    seen, todo = set(), [(col, row)]
    while todo:
        c, r = todo.pop()
        if (c, r) in seen or w.solid(c, r):
            continue
        seen.add((c, r))
        todo += [(c + 1, r), (c - 1, r), (c, r + 1), (c, r - 1)]
    return seen


@pytest.mark.parametrize("path", LEVELS, ids=lambda p: p.stem)
def test_level_is_playable(path: Path) -> None:
    level = TileMap.parse(path.read_text())
    w = World(level)  # parses, islands are rectangles, exactly one player start
    assert level.header.get("name") and level.header.get("about")
    assert w.enemies_left > 0
    start = (int(w.player.x // TILE), int(w.player.y // TILE))
    sea = water_reachable_from(w, *start)
    for ship in (w.player, *w.enemies):
        assert not w._blocked(ship, ship.x, ship.y, ship.heading), f"{ship.kind} starts aground"
        assert (int(ship.x // TILE), int(ship.y // TILE)) in sea, f"{ship.kind} unreachable"
    for fort in w.forts:
        col, row = int(fort.x // TILE), int(fort.y // TILE)
        coast = {(col + 1, row), (col - 1, row), (col, row + 1), (col, row - 1)}
        assert coast & sea, f"fort at {(col, row)} must be on a coast the player can reach"


@pytest.mark.parametrize("path", LEVELS, ids=lambda p: p.stem)
def test_enemies_steer_clear_of_land(path: Path) -> None:
    """Awake enemies hunt a sitting player for a minute without running aground."""
    w = World(TileMap.parse(path.read_text()))
    for ship in w.enemies:
        ship.awake = True
    w.player.hull = 10**6  # survive the whole minute
    groundings = 0
    for _ in range(round(60 / DT)):
        w.player.speed = 0
        w.step(DT, Intent(sail=-1))
        groundings += sum(e.kind == "ground" for e in w.events)
    assert groundings <= 2


# --- sailing ----------------------------------------------------------------------


def test_ship_reaches_sail_speed_and_turns_clockwise_to_the_right() -> None:
    w = world(OPEN_SEA)
    run(w, 3)
    assert w.player.speed == pytest.approx(SPECS["player"].speeds[1])
    assert w.player.heading == 0
    run(w, 0.5, Intent(turn=1))
    assert w.player.heading > 0  # clockwise on screen: the bow swings down
    w.step(DT, Intent(sail=1))
    w.step(DT, Intent(sail=1))
    assert w.player.sail == len(SPECS["player"].speeds) - 1  # clamped at full sail


def test_running_aground_hurts_once_and_bounces_back() -> None:
    w = world("......##\n.P....##\n......##\n")
    w.player.sail = 2
    run(w, 3)
    assert w.player.hull == SPECS["player"].hull - 1
    assert not w._blocked(w.player, w.player.x, w.player.y, w.player.heading)
    run(w, 1, Intent(turn=1))  # it can turn away instead of being stuck
    assert w.player.heading > 1


def test_ships_glide_along_a_coast_they_meet_at_an_angle() -> None:
    w = world("\n".join(["." * 20, ".P" + "." * 18, "." * 20, "#" * 20, "#" * 20]))
    w.player.heading = 0.6  # angled down toward the shore
    run(w, 3)
    assert w.player.x > 4 * TILE  # kept moving east along the shore
    assert w.player.hull == SPECS["player"].hull


# --- guns --------------------------------------------------------------------------


def test_volley_fires_out_of_both_sides_then_reloads() -> None:
    w = world(OPEN_SEA)
    w.step(DT, Intent(fire=True))
    guns = SPECS["player"].guns
    assert len(w.balls) == 2 * guns
    assert sorted(round(b.vy) > 0 for b in w.balls) == [False] * guns + [True] * guns
    assert all(abs(b.vy) > abs(b.vx) for b in w.balls)  # sideways, not ahead
    w.step(DT, Intent(fire=True))
    assert len(w.balls) == 2 * guns  # still loading


def test_a_press_just_before_the_guns_load_still_fires() -> None:
    w = world(OPEN_SEA)
    w.step(DT, Intent(fire=True))
    run(w, SPECS["player"].reload - 0.1)
    w.step(DT, Intent(fire=True))
    run(w, 0.15)
    assert w.player.reload > 0  # fired again as soon as it could


def test_broadside_sinks_a_sloop_alongside_and_its_crew_repairs_you() -> None:
    w = world(OPEN_SEA)
    sloop = Ship("sloop", w.player.x, w.player.y + 90, 0.0)
    w.enemies = [sloop]
    w.step(DT, Intent(fire=True))
    run(w, BALL_LIFE)
    assert sloop.hull == SPECS["sloop"].hull - SPECS["player"].guns
    assert sloop.awake
    w.player.reload = 0
    w.step(DT, Intent(fire=True))
    run(w, BALL_LIFE)
    assert not sloop.afloat
    assert len(w.crew) == 1
    w.player.hull = 3
    w.crew = [Crew(w.player.x + 20, w.player.y)]
    w.step(DT)
    assert w.player.hull == 3 + CREW_REPAIR


def test_a_ball_straight_ahead_never_leaves_the_guns() -> None:
    w = world(OPEN_SEA)
    sloop = Ship("sloop", w.player.x + 100, w.player.y, 0.0)
    w.enemies = [sloop]
    w.step(DT, Intent(fire=True))
    w.player.sail = 0
    run(w, BALL_LIFE)
    assert sloop.hull == SPECS["sloop"].hull


def test_lead_accounts_for_relative_motion() -> None:
    w = world(OPEN_SEA)
    p = w.player
    target = Ship("sloop", p.x, p.y + 100, 0.0)
    assert off_beam(p, target) == pytest.approx(0)
    target.speed = 60  # moving the same way as a stopped shooter: aim ahead of it
    assert off_beam(p, target) > 0.2
    p.speed = 60  # sailing side by side: no lead needed
    assert off_beam(p, target) == pytest.approx(0)


# --- enemies -------------------------------------------------------------------------


def test_sloop_turns_side_on_and_fires_at_a_sitting_player() -> None:
    w = world(OPEN_SEA)
    w.enemies = [Ship("sloop", w.player.x + 200, w.player.y + 60, math.pi)]
    hull = w.player.hull
    for _ in range(round(20 / DT)):
        w.player.speed = 0
        w.step(DT, Intent(sail=-1))
    assert w.player.hull < hull


def test_dinghy_rams_and_is_destroyed() -> None:
    w = world(OPEN_SEA)
    dinghy = Ship("dinghy", w.player.x + 150, w.player.y, math.pi)
    w.enemies = [dinghy]
    for _ in range(round(5 / DT)):
        w.player.speed = 0
        w.step(DT, Intent(sail=-1))
    assert not dinghy.afloat
    assert w.player.hull == SPECS["player"].hull - RAM_DAMAGE
    assert any(e.kind == "boom" for e in w.events) or not dinghy.afloat


def test_fort_aims_fires_and_can_be_destroyed() -> None:
    w = world("....##...\n....#F...\n.........\n.........\n.......P.\n", heading="n")
    (fort,) = w.forts
    hull = w.player.hull
    for _ in range(round(8 / DT)):
        w.player.speed = 0
        w.step(DT, Intent(sail=-1))
    assert w.player.hull < hull  # its balls clear its own island
    w.player.reload = 0
    w.player.heading = 0  # starboard guns face south: aim the port side north at the fort
    for _ in range(FORT_HULL):
        w.player.x, w.player.y, w.player.speed = fort.x, fort.y + 90, 0
        w.player.reload = 0
        w.step(DT, Intent(fire=True))
        run(w, BALL_LIFE)
        if not fort.standing:
            break
    assert not fort.standing


# --- winning and losing -------------------------------------------------------------


def test_clearing_waits_for_the_last_wreck_then_reports() -> None:
    w = world(OPEN_SEA)
    w.enemies = [Ship("sloop", w.player.x + 300, w.player.y + 100, 0.0)]
    w.enemies[0].hull = 0
    w.step(DT)
    assert w.ending is Status.CLEARED  # decided, but not shown until the wreck is watched
    assert w.status.value == "playing"
    run(w, END_DELAY + 0.1)
    assert w.status is Status.CLEARED
    time = w.time
    run(w, 1)
    assert w.time == time  # the clock stopped when the last enemy went down


def test_losing_your_hull_fails_the_level() -> None:
    w = world(OPEN_SEA)
    w.enemies = [Ship("sloop", 0, 0, 0.0)]
    w.player.hull = 1
    w._damage(w.player, 1)
    run(w, END_DELAY + 0.1)
    assert w.status is Status.FAILED


@pytest.mark.parametrize("course", [0.0, math.pi / 2, math.pi, -math.pi / 2, -math.pi / 4])
def test_ship_turns_to_the_course_it_is_given_and_stays_on_it(course: float) -> None:
    w = world(OPEN_SEA)
    for _ in range(round(2.5 / DT)):
        w.step(DT, Intent(toward=course))
    assert abs(turn_toward(w.player.heading, course)) < 0.1


def test_events_say_whose_ship_it_was() -> None:
    w = world(OPEN_SEA)
    w.step(DT, Intent(fire=True))
    assert {(event.kind, event.mine) for event in w.events} == {("fire", True)}
