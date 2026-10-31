import copy
import math
from dataclasses import dataclass, field, replace

import pytest

from pigames.games.slingshot.levels import LEVELS
from pigames.games.slingshot.world import (
    FLIGHT_SPEED,
    MAX_FLIGHT,
    RESPAWN_DELAY,
    RESTART_DELAY,
    SHIELD_TIME,
    SHIPS,
    Hazard,
    Level,
    Station,
    Status,
    World,
)

DT = 1 / 60
TRY_EVERY = 0.05  # the solver tries a launch this often around each orbit
MIN_WINDOW = 3  # ...and only trusts a route that works for this many tries in a row (~0.1s)

LINE = Level(
    name="line",
    about="",
    stations=(Station(110, 195, "large"), Station(320, 195), Station(530, 195, exit=True)),
)


def run(world: World, seconds: float) -> None:
    for _ in range(round(seconds / DT)):
        world.step(DT)


def fly(world: World) -> None:
    """Launch now and keep flying until caught somewhere, cleared or crashed."""
    world.step(DT, launch=True)
    while world.status is Status.PLAYING and world.ship.station is None:
        world.step(DT)


# --- rules -----------------------------------------------------------------------


def test_ship_starts_on_top_of_the_first_orbit_heading_right() -> None:
    world = World(LINE)
    assert world.ship.station == 0
    assert world.ship.x == pytest.approx(110)
    assert world.ship.y == pytest.approx(195 - 40)
    assert math.cos(world.ship.heading) == pytest.approx(1)


def test_orbiting_keeps_the_distance_and_goes_clockwise() -> None:
    world = World(LINE)
    run(world, 0.2)
    ship = world.ship
    assert math.dist((ship.x, ship.y), (110, 195)) == pytest.approx(40)
    assert ship.x > 110  # moved from the top towards the right: clockwise on screen


def test_launch_flies_along_the_tangent_at_flight_speed() -> None:
    world = World(LINE)
    world.step(DT, launch=True)
    assert world.ship.station is None
    assert math.hypot(world.ship.vx, world.ship.vy) == pytest.approx(FLIGHT_SPEED)
    assert world.ship.vx > 0


def test_straight_shot_is_caught_by_the_next_station() -> None:
    world = World(LINE)
    fly(world)
    assert world.ship.station == 1
    assert world.status is Status.PLAYING


def test_spin_follows_the_way_the_ship_came_in() -> None:
    # Passing above the station going right means circling clockwise; below, counter-clockwise.
    above = World(LINE)
    fly(above)
    assert above.ship.spin == 1
    below = World(replace(LINE, start_angle=math.pi / 2, start_spin=-1))
    fly(below)
    assert below.ship.station == 1
    assert below.ship.spin == -1


def test_caught_ship_settles_onto_the_orbit() -> None:
    world = World(LINE)
    fly(world)
    run(world, 1.0)
    cx, cy = world.station_position(1)
    assert math.dist((world.ship.x, world.ship.y), (cx, cy)) == pytest.approx(34)


def test_reaching_the_exit_clears_the_level() -> None:
    world = World(LINE)
    fly(world)
    run(world, 2 * math.pi / 2.2 - 0.3)  # nearly a full lap, back near the top
    while not (math.cos(world.ship.heading) > 0.999):
        world.step(DT / 4)
    fly(world)
    assert world.status is Status.CLEARED


def test_flying_off_screen_is_lost_and_respawns_at_the_launch_point() -> None:
    world = World(LINE)
    run(world, 0.7)  # heading down-right, past the middle station
    launched_at = (world.ship.x, world.ship.y)
    fly(world)
    assert (world.status, world.lost, world.ships) == (Status.CRASHED, True, SHIPS - 1)
    run(world, RESPAWN_DELAY + DT)
    assert world.status is Status.PLAYING
    assert world.ship.station == 0
    assert world.ship.x == pytest.approx(launched_at[0], abs=1)
    assert world.ship.y == pytest.approx(launched_at[1], abs=1)
    assert world.shield > 0


def test_losing_the_last_ship_restarts_the_level() -> None:
    level = Level(name="c", about="", stations=LINE.stations, crystals=((215, 155),))
    world = World(level)
    fly(world)  # takes the crystal on the way to the middle station
    assert world.taken == [True]
    run(world, 0.7)  # aim down-right, off screen
    for lost in range(SHIPS):
        assert world.ships == SHIPS - lost
        fly(world)
        assert world.status is Status.CRASHED
        run(world, RESPAWN_DELAY + DT)
    assert world.status is Status.CRASHED, "the last crash waits longer"
    run(world, RESTART_DELAY - RESPAWN_DELAY)
    assert (world.status, world.ships) == (Status.PLAYING, SHIPS)
    assert world.ship.station == 0  # back at the start, not the checkpoint
    assert world.taken == [False]
    assert world.time < 0.1
    assert world.shield == 0


def test_flight_time_is_capped() -> None:
    # A ship looping between wells could stay on screen forever: it is lost after MAX_FLIGHT.
    world = World(LINE)
    world.step(DT, launch=True)
    world.ship.flight = MAX_FLIGHT - DT / 2
    world.step(DT)
    assert world.status is Status.CRASHED
    assert world.lost


def test_hitting_a_rock_crashes_but_the_shield_protects() -> None:
    level = Level(name="rock", about="", stations=LINE.stations, hazards=(Hazard(215, 155),))
    world = World(level)
    fly(world)
    assert world.status is Status.CRASHED
    assert not world.lost
    run(world, RESPAWN_DELAY + DT)
    fly(world)  # same shot again, inside the shield: straight through
    assert world.shield < SHIELD_TIME
    assert world.ship.station == 1


def test_crystals_are_collected_on_the_way() -> None:
    level = Level(name="c", about="", stations=LINE.stations, crystals=((215, 155), (215, 250)))
    world = World(level)
    fly(world)
    assert world.taken == [True, False]
    assert world.crystals == 1


def test_hazard_circles_its_station_at_a_fixed_distance() -> None:
    stations = (Station(100, 100, move=(30, 0, 2.0)),)
    hazard = Hazard(100, 50, around=0, speed=1.0)
    for t in (0.0, 0.7, 1.9):
        cx, cy = stations[0].position(t)
        assert math.dist(hazard.position(t, stations), (cx, cy)) == pytest.approx(50)


def test_station_sways_and_carries_its_orbiting_ship() -> None:
    level = Level(name="s", about="", stations=(Station(100, 195, move=(0, 50, 4.0)),))
    world = World(level)
    run(world, 1.0)  # a quarter period: the station is at its lowest
    assert world.station_position(0)[1] == pytest.approx(245, abs=0.5)
    assert math.dist((world.ship.x, world.ship.y), world.station_position(0)) == pytest.approx(34)


# --- every level is beatable -------------------------------------------------------


@dataclass
class Survey:
    reached: dict[int, World] = field(default_factory=dict)  # station -> a world orbiting it
    cleared: bool = False
    crystals: set[int] = field(default_factory=set)


def survey(level: Level) -> Survey:
    """Breadth-first over stations: from each one reached, try a launch every TRY_EVERY
    seconds for a full lap. A hop counts only if MIN_WINDOW tries in a row land on the same
    station, so a human has a real window, not a frame-perfect one."""
    result = Survey(reached={0: World(level)})
    queue = [0]
    while queue:
        here = queue.pop(0)
        base = result.reached[here]
        lap = 2 * math.pi / level.stations[here].spin
        outcomes: list[tuple[int | None, World]] = []
        for attempt in range(round(lap / TRY_EVERY)):
            world = copy.deepcopy(base)
            world.step(attempt * TRY_EVERY)
            if world.status is Status.PLAYING:
                fly(world)
            landed = world.status is not Status.CRASHED and world.ship.station != here
            outcomes.append((world.ship.station if landed else None, world))
            if landed:
                result.crystals |= {i for i, taken in enumerate(world.taken) if taken}
        for start in range(len(outcomes)):
            window = [outcomes[(start + i) % len(outcomes)] for i in range(MIN_WINDOW)]
            target = window[0][0]
            if target is None or any(other != target for other, _ in window):
                continue
            middle = window[MIN_WINDOW // 2][1]
            if middle.status is Status.CLEARED:
                result.cleared = True
            elif target not in result.reached:
                result.reached[target] = middle
                queue.append(target)
    return result


@pytest.mark.parametrize("level", LEVELS, ids=lambda level: level.name)
def test_level_can_be_cleared_and_every_crystal_reached(level: Level) -> None:
    result = survey(level)
    assert result.cleared, f"no reliable route to the exit; reached {sorted(result.reached)}"
    missing = set(range(len(level.crystals))) - result.crystals
    assert not missing, f"crystals never collected: {[level.crystals[i] for i in missing]}"


@pytest.mark.parametrize("level", LEVELS, ids=lambda level: level.name)
def test_level_starts_safe(level: Level) -> None:
    world = World(level)
    run(world, 2 * math.pi / level.stations[0].spin)  # a full lap without launching
    assert world.status is Status.PLAYING, "the ship gets hit just waiting at the start"


def test_level_names_are_unique() -> None:
    assert len({level.name for level in LEVELS}) == len(LEVELS)
