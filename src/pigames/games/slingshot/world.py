"""Slingshot rules: orbit a station, let go at the right moment, get caught by the next one.
Pure Python, no pygame.

Units are screen pixels, seconds and radians. Angles follow the screen: 0 points right and
they grow clockwise (y points down), so `spin = 1` means clockwise on screen.

How it plays:
- The ship circles a station. Launching sends it off along the tangent at FLIGHT_SPEED.
- In flight it goes straight, except that a station's gravity well (not the one it just
  left) bends its path a little towards that station.
- Crossing a station's capture ring puts the ship in orbit there. Which way it circles
  follows from how it came in, like a ball on a string.
- Reaching the exit station clears the level. Crystals are optional extras.
- Hitting a hazard or drifting off screen costs one of SHIPS tries: after a short pause
  the ship reappears where it last launched from, briefly shielded. Losing the last one
  restarts the whole level (clock and crystals too).
"""

import math
from dataclasses import dataclass, field
from enum import Enum

WIDTH, HEIGHT = 640, 360
PLAY_TOP = 30  # the HUD band above this is not part of space

STEP = 1 / 120  # physics substep: the ship moves ~2px per step
FLIGHT_SPEED = 230
SPIN = 2.2  # rad/s around a station (one lap in ~2.9s)
ORBIT = {"small": 34, "large": 40, "exit": 44}  # orbit radius per station kind
CAPTURE_MARGIN = 12  # a station catches the ship this far outside its orbit
WELL = 3.0  # a station's gravity reaches this many orbit radii
PULL = 1100  # px/s² towards a station at its centre, fading to 0 at the well's edge
SETTLE_SPEED = 50  # px/s the ship eases onto its orbit after being caught
LOST_MARGIN = 20  # this far off screen counts as lost in space
MAX_FLIGHT = 6.0  # seconds; a ship still flying by then is lost
SHIPS = 3  # tries per attempt at a level
RESPAWN_DELAY = 1.0
RESTART_DELAY = 2.0  # a longer pause after the last ship, before the level starts over
SHIELD_TIME = 1.2

# Hitboxes, measured inside the sprites (forgive scrapes rather than cause ghost hits).
SHIP_RADIUS = 7
CRYSTAL_RADIUS = 9
HAZARD_RADIUS = {"rock": 12, "pebble": 7, "drone": 10}

Point = tuple[float, float]
Sway = tuple[float, float, float]  # (dx, dy, period): swings up to dx, dy either side


class Status(Enum):
    PLAYING = "playing"
    CRASHED = "crashed"  # waiting to respawn
    CLEARED = "cleared"


def sway(x: float, y: float, move: Sway | None, t: float) -> Point:
    if move is None:
        return x, y
    dx, dy, period = move
    s = math.sin(2 * math.pi * t / period)
    return x + dx * s, y + dy * s


@dataclass(frozen=True)
class Station:
    x: float
    y: float
    size: str = "small"  # small / large (the exit has its own size)
    spin: float = SPIN
    exit: bool = False
    move: Sway | None = None

    @property
    def orbit(self) -> float:
        return ORBIT["exit" if self.exit else self.size]

    @property
    def capture(self) -> float:
        return self.orbit + CAPTURE_MARGIN

    @property
    def well(self) -> float:
        return self.orbit * WELL

    def position(self, t: float) -> Point:
        return sway(self.x, self.y, self.move, t)


@dataclass(frozen=True)
class Hazard:
    x: float  # where it is at time 0
    y: float
    kind: str = "rock"  # rock / pebble / drone
    around: int | None = None  # circles this station (index), keeping its starting distance
    speed: float = 0.0  # rad/s when circling; positive is clockwise
    move: Sway | None = None  # or sways about (x, y)

    def position(self, t: float, stations: tuple[Station, ...]) -> Point:
        if self.around is None:
            return sway(self.x, self.y, self.move, t)
        station = stations[self.around]
        start = math.atan2(self.y - station.y, self.x - station.x)
        distance = math.dist((self.x, self.y), (station.x, station.y))
        cx, cy = station.position(t)
        angle = start + self.speed * t
        return cx + distance * math.cos(angle), cy + distance * math.sin(angle)


@dataclass(frozen=True)
class Level:
    name: str
    about: str  # one line on the level's idea, shown when selected
    stations: tuple[Station, ...]  # the first one is the start
    crystals: tuple[Point, ...] = ()
    hazards: tuple[Hazard, ...] = ()
    start_angle: float = -math.pi / 2  # where on the first orbit the ship starts (top)
    start_spin: int = 1


@dataclass
class Ship:
    x: float = 0.0
    y: float = 0.0
    heading: float = 0.0  # where the nose points
    station: int | None = None  # orbiting this station, or None while flying
    angle: float = 0.0  # position on the orbit
    spin: int = 1  # 1 clockwise, -1 counter-clockwise
    radius: float = 0.0  # distance from the station; eases to its orbit
    vx: float = 0.0
    vy: float = 0.0
    left: int | None = None  # launched from here; ignored until clear of its well
    flight: float = 0.0  # seconds since launch


@dataclass
class World:
    level: Level
    time: float = 0.0
    status: Status = Status.PLAYING
    ships: int = SHIPS  # tries left, counting the one in play
    shield: float = 0.0
    respawn_in: float = 0.0
    wreck: Point | None = None  # where the last crash happened
    lost: bool = False  # the last crash was drifting off screen, not a hit
    ship: Ship = field(default_factory=Ship)
    taken: list[bool] = field(default_factory=list)
    checkpoint: tuple[int, float, int] = (0, 0.0, 1)  # station, angle, spin
    events: list[str] = field(default_factory=list)  # what happened in the last step

    def __post_init__(self) -> None:
        self._restart()

    @property
    def crash_delay(self) -> float:
        """How long the current crash pause lasts in total."""
        return RESPAWN_DELAY if self.ships > 0 else RESTART_DELAY

    @property
    def crystals(self) -> int:
        return sum(self.taken)

    def station_position(self, index: int) -> Point:
        return self.level.stations[index].position(self.time)

    def hazard_position(self, index: int) -> Point:
        return self.level.hazards[index].position(self.time, self.level.stations)

    def step(self, dt: float, *, launch: bool = False) -> None:
        self.events.clear()
        if launch and self.status is Status.PLAYING and self.ship.station is not None:
            self._launch()
        while dt > 1e-9 and self.status is not Status.CLEARED:
            h = min(STEP, dt)
            dt -= h
            self._substep(h)

    # --- internals ------------------------------------------------------------

    def _substep(self, h: float) -> None:
        self.time += h  # hazards keep moving while the ship waits to respawn
        if self.status is Status.CRASHED:
            self.respawn_in -= h
            if self.respawn_in <= 0 and self.ships > 0:
                self._respawn()
            elif self.respawn_in <= 0:
                self._restart()
            return
        self.shield = max(0.0, self.shield - h)
        if self.ship.station is not None:
            self._orbit(h)
        else:
            self._fly(h)
        if self.status is Status.PLAYING:
            self._collect()
            self._check_hazards()

    def _orbit(self, h: float) -> None:
        ship = self.ship
        assert ship.station is not None
        station = self.level.stations[ship.station]
        ship.angle = (ship.angle + ship.spin * station.spin * h) % math.tau
        ship.radius = max(station.orbit, ship.radius - SETTLE_SPEED * h)
        self._place_on_orbit()

    def _place_on_orbit(self) -> None:
        ship = self.ship
        assert ship.station is not None
        cx, cy = self.station_position(ship.station)
        ship.x = cx + ship.radius * math.cos(ship.angle)
        ship.y = cy + ship.radius * math.sin(ship.angle)
        ship.heading = ship.angle + ship.spin * math.pi / 2  # along the orbit

    def _launch(self) -> None:
        ship = self.ship
        assert ship.station is not None
        self.checkpoint = (ship.station, ship.angle, ship.spin)
        ship.left, ship.station, ship.flight = ship.station, None, 0.0
        self.events.append("launch")
        ship.vx = FLIGHT_SPEED * math.cos(ship.heading)
        ship.vy = FLIGHT_SPEED * math.sin(ship.heading)

    def _fly(self, h: float) -> None:
        ship = self.ship
        stations = self.level.stations
        ax = ay = 0.0
        for index, station in enumerate(stations):
            if index == ship.left:
                continue
            cx, cy = self.station_position(index)
            distance = math.dist((ship.x, ship.y), (cx, cy))
            if 0 < distance < station.well:
                pull = PULL * (1 - distance / station.well) / distance
                ax += (cx - ship.x) * pull
                ay += (cy - ship.y) * pull
        # Gravity only bends the path: the speed stays the same, so flights stay predictable.
        vx, vy = ship.vx + ax * h, ship.vy + ay * h
        scale = FLIGHT_SPEED / math.hypot(vx, vy)
        ship.vx, ship.vy = vx * scale, vy * scale
        ship.x += ship.vx * h
        ship.y += ship.vy * h
        ship.heading = math.atan2(ship.vy, ship.vx)
        ship.flight += h

        if ship.left is not None:
            cx, cy = self.station_position(ship.left)
            if math.dist((ship.x, ship.y), (cx, cy)) > stations[ship.left].well:
                ship.left = None
        for index, station in enumerate(stations):
            if index == ship.left:
                continue
            cx, cy = self.station_position(index)
            if math.dist((ship.x, ship.y), (cx, cy)) <= station.capture:
                self._capture(index, cx, cy)
                return
        off_screen = not (
            -LOST_MARGIN < ship.x < WIDTH + LOST_MARGIN
            and PLAY_TOP - LOST_MARGIN < ship.y < HEIGHT + LOST_MARGIN
        )
        if off_screen or ship.flight > MAX_FLIGHT:
            self._crash(lost=True)

    def _capture(self, index: int, cx: float, cy: float) -> None:
        ship = self.ship
        rx, ry = ship.x - cx, ship.y - cy
        ship.spin = 1 if rx * ship.vy - ry * ship.vx >= 0 else -1  # keep turning the same way
        ship.station, ship.left = index, None
        ship.angle = math.atan2(ry, rx)
        ship.radius = math.hypot(rx, ry)
        ship.vx = ship.vy = 0.0
        self._place_on_orbit()
        if self.level.stations[index].exit:
            self.status = Status.CLEARED
            self.events.append("cleared")
        else:
            self.events.append("caught")

    def _collect(self) -> None:
        reach = SHIP_RADIUS + CRYSTAL_RADIUS
        for index, crystal in enumerate(self.level.crystals):
            if not self.taken[index] and math.dist((self.ship.x, self.ship.y), crystal) < reach:
                self.taken[index] = True
                self.events.append("crystal")

    def _check_hazards(self) -> None:
        if self.shield > 0:
            return
        for index, hazard in enumerate(self.level.hazards):
            reach = SHIP_RADIUS + HAZARD_RADIUS[hazard.kind]
            if math.dist((self.ship.x, self.ship.y), self.hazard_position(index)) < reach:
                self._crash(lost=False)
                return

    def _crash(self, *, lost: bool) -> None:
        self.status = Status.CRASHED
        self.ships -= 1
        self.wreck = (self.ship.x, self.ship.y)
        self.lost = lost
        self.events.append("failed" if self.ships == 0 else "lost" if lost else "crash")
        self.respawn_in = self.crash_delay

    def _respawn(self) -> None:
        station, angle, spin = self.checkpoint
        self.ship = Ship(station=station, angle=angle, spin=spin,
                         radius=self.level.stations[station].orbit)  # fmt: skip
        self._place_on_orbit()
        self.status = Status.PLAYING
        self.shield = SHIELD_TIME

    def _restart(self) -> None:
        """Back to the very start of the level: clock, crystals and ships reset."""
        self.time = 0.0
        self.ships = SHIPS
        self.taken = [False] * len(self.level.crystals)
        self.checkpoint = (0, self.level.start_angle, self.level.start_spin)
        self._respawn()
        self.shield = 0.0
