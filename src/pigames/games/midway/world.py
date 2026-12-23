"""Midway's rules: pure Python, no pygame, so every rule is unit-testable.

A fairground stall with three lanes of targets sliding past (back to front: big targets,
ducks, small plates), each partly hidden behind a strip of grass or water. A button-steered
crosshair aims; wind shifts every shot sideways, more for the far lanes. Shots land
instantly. Coordinates are screen pixels (640x360, y grows downwards).
"""

import math
import random
from dataclasses import dataclass, field
from typing import Literal

from pigames.config import WIDTH

# --- the stall ----------------------------------------------------------------

CURTAIN_X = 44  # the side curtains hide everything closer than this to the screen edges
AIM_TOP, AIM_BOTTOM = 56, 316  # crosshair stays between the valance and the counter

COLOURS = ("yellow", "brown", "red", "blue")  # hits of the same colour in a row chain up
WHITE = "white"  # never shoot white: it costs time

# --- shapes: hit circles as (dx, dy, r) from the sprite centre, for a sprite facing right.
# Measured from the sprites' alpha and sized inside them, so scratches count as misses
# rather than empty pixels counting as hits.


Circle = tuple[float, float, float]


@dataclass(frozen=True)
class Shape:
    body: tuple[Circle, ...]
    bullseye: Circle  # inside the body; worth double
    points: int


TARGET = Shape(body=((0, 0, 30),), bullseye=(0, 0, 13), points=10)  # 64 px disc
DUCK = Shape(body=((-1, 8, 20), (7, -12, 9)), bullseye=(-1, 10, 9), points=10)  # 50x48
PLATE = Shape(body=((0, 0, 20),), bullseye=(0, 0, 9), points=15)  # 44 px disc


@dataclass(frozen=True)
class Lane:
    y: float  # centre line of the targets
    cover_y: float  # shots aimed below this hit the grass / water in front of the lane
    speed: float  # px/s in round 1
    direction: int  # +1 slides right, -1 left
    drift: float  # px of sideways shot shift per point of wind: far lanes drift more
    bob: float  # px of up/down bobbing
    shape: Shape
    gap: tuple[float, float]  # px between neighbouring targets


LANES = (  # back to front, the order they are drawn; shots test them front to back
    Lane(y=118, cover_y=160, speed=45, direction=1, drift=6, bob=0, shape=TARGET, gap=(90, 170)),
    Lane(y=206, cover_y=232, speed=60, direction=-1, drift=4, bob=3, shape=DUCK, gap=(70, 150)),
    Lane(y=272, cover_y=300, speed=85, direction=1, drift=2, bob=2, shape=PLATE, gap=(80, 190)),
)
EDGE = 40  # targets enter and leave this far outside the screen

SINK_TIME = 0.35  # a hit target drops behind its cover for this long, then is gone
SINK_DEPTH = 60.0

# --- crosshair, gun, wind -------------------------------------------------------

AIM_START, AIM_ACCEL, AIM_MAX = 80.0, 900.0, 320.0  # px/s, px/s^2, px/s: precise taps, fast sweeps
DRAG = 1.3  # screen pixels per phone pixel: a sweep from side to side takes one long drag
CLIP = 6
RELOAD_TIME = 0.6
FIRE_COOLDOWN = 0.12
MAX_CHAIN = 4  # multiplier cap

WIND_MAX = 5
GUST_EVERY = (8.0, 12.0)  # seconds between wind changes within a round
GUST_WARNING = 1.0  # the arrow blinks this long before the new wind applies

WHITE_PENALTY = 5.0  # seconds off the clock


def wind_limit(round_number: int) -> int:
    return min(WIND_MAX, round_number)


def speed_factor(round_number: int) -> float:
    return min(1.8, 1 + 0.1 * (round_number - 1))


def white_chance(round_number: int) -> float:
    return min(0.3, 0.1 + 0.03 * (round_number - 1))


def goal(round_number: int, duration: float) -> int:
    """Round score needed to go on, in a round of `duration` seconds (tuned with the test bot)."""
    return round((300 + 45 * (round_number - 1)) * duration / 45 / 10) * 10


@dataclass
class Target:
    x: float
    colour: str
    phase: float  # bobbing offset
    hit_at: float | None = None  # world time of the hit; it sinks, then goes


@dataclass
class Crosshair:
    x: float = WIDTH / 2
    y: float = 190.0
    held: float = 0.0  # seconds any direction has been held: speed ramps up with it

    def step(self, dt: float, dx: int, dy: int, *, speed: float = 1.0) -> None:
        """Move by held directions (-1/0/1). Stops dead on release, so taps are precise."""
        if not (dx or dy):
            self.held = 0.0
            return
        self.held += dt
        velocity = min(AIM_MAX, AIM_START + AIM_ACCEL * self.held) * speed
        self.x = min(WIDTH - CURTAIN_X, max(CURTAIN_X, self.x + dx * velocity * dt))
        self.y = min(AIM_BOTTOM, max(AIM_TOP, self.y + dy * velocity * dt))

    def drag(self, x: float, y: float) -> None:
        """Move with a thumb on the phone, which went `x`, `y` phone pixels."""
        self.x = min(WIDTH - CURTAIN_X, max(CURTAIN_X, self.x + x * DRAG))
        self.y = min(AIM_BOTTOM, max(AIM_TOP, self.y + y * DRAG))


@dataclass
class Gun:
    ammo: int = CLIP
    reload_left: float = 0.0
    cooldown: float = 0.0

    @property
    def reloading(self) -> bool:
        return self.reload_left > 0

    def step(self, dt: float) -> None:
        self.cooldown = max(0.0, self.cooldown - dt)
        if self.reloading:
            self.reload_left -= dt
            if not self.reloading:
                self.ammo = CLIP

    def reload(self) -> None:
        if not self.reloading and self.ammo < CLIP:
            self.reload_left = RELOAD_TIME

    def fire(self) -> bool:
        """True if a shot leaves the barrel. Pulling the trigger on empty starts a reload."""
        if self.reloading or self.cooldown > 0:
            return False
        if self.ammo == 0:
            self.reload()
            return False
        self.ammo -= 1
        self.cooldown = FIRE_COOLDOWN
        return True


@dataclass
class Wind:
    """Signed strength: -5 (blowing left) .. 5 (blowing right). Gusts are announced first."""

    rng: random.Random
    limit: int
    value: int = 0
    coming: int | None = None  # the next value while the warning shows
    timer: float = 0.0  # until the next announcement, or (while warning) until it applies

    def __post_init__(self) -> None:
        self.value = self._pick()
        self.timer = self.rng.uniform(*GUST_EVERY)

    @property
    def warning(self) -> bool:
        return self.coming is not None

    def step(self, dt: float) -> None:
        self.timer -= dt
        if self.timer > 0:
            return
        if self.coming is None:
            self.coming, self.timer = self._pick(), GUST_WARNING
        else:
            self.value, self.coming = self.coming, None
            self.timer = self.rng.uniform(*GUST_EVERY)

    def _pick(self) -> int:
        if self.limit == 0:
            return 0
        options = [v for v in range(-self.limit, self.limit + 1) if v != self.value]
        return self.rng.choice(options)


ShotKind = Literal["miss", "hit", "bullseye", "white"]


@dataclass(frozen=True)
class Shot:
    x: float  # where it landed, after the wind
    y: float
    kind: ShotKind
    points: int = 0
    multiplier: int = 0


@dataclass
class World:
    """One round. The run's total score carries over via `next_round`."""

    rng: random.Random = field(default_factory=random.Random)
    number: int = 1
    duration: float = 45.0
    total: int = 0  # whole run, including this round
    aim_speed: float = 1.0  # crosshair speed setting
    score: int = 0  # this round
    time: float = 0.0
    time_left: float = 0.0
    chain_colour: str | None = None
    chain: int = 0
    crosshair: Crosshair = field(default_factory=Crosshair)
    gun: Gun = field(default_factory=Gun)
    wind: Wind = field(init=False)
    lanes: list[list[Target]] = field(init=False)
    until_spawn: list[float] = field(init=False)  # px of travel before each lane's next target
    shots: list[Shot] = field(default_factory=list)  # fired during the last step

    def __post_init__(self) -> None:
        self.time_left = self.duration
        self.wind = Wind(self.rng, wind_limit(self.number))
        self.lanes = [[] for _ in LANES]
        self.until_spawn = [0.0 for _ in LANES]
        for index, lane in enumerate(LANES):  # start with each lane already filled
            first = x = self.rng.uniform(0, lane.gap[1])  # distance from the entry side
            while x < WIDTH + EDGE:
                self._spawn(index, x if lane.direction > 0 else WIDTH - x)
                x += self.rng.uniform(*lane.gap)
            # the next one follows the target nearest the entry edge, a gap behind it
            self.until_spawn[index] = max(0.0, self.rng.uniform(*lane.gap) - first - EDGE)

    @property
    def goal(self) -> int:
        return goal(self.number, self.duration)

    @property
    def over(self) -> bool:
        return self.time_left <= 0

    @property
    def passed(self) -> bool:
        return self.score >= self.goal

    @property
    def multiplier(self) -> int:
        return min(MAX_CHAIN, max(1, self.chain))

    def next_round(self) -> "World":
        return World(
            rng=self.rng,
            number=self.number + 1,
            duration=self.duration,
            total=self.total,
            aim_speed=self.aim_speed,
            crosshair=Crosshair(self.crosshair.x, self.crosshair.y),
        )

    # --- stepping ---------------------------------------------------------------

    def step(
        self,
        dt: float,
        *,
        dx: int = 0,
        dy: int = 0,
        dragged: tuple[float, float] = (0.0, 0.0),
        fire: bool = False,
        reload: bool = False,
    ) -> None:
        self.shots.clear()
        if self.over:
            return
        self.time += dt
        self.time_left = max(0.0, self.time_left - dt)
        self.wind.step(dt)
        self.crosshair.step(dt, dx, dy, speed=self.aim_speed)
        self.crosshair.drag(dragged[0] * self.aim_speed, dragged[1] * self.aim_speed)
        self.gun.step(dt)
        self._move_targets(dt)
        if reload:
            self.gun.reload()
        if fire and self.gun.fire():
            self._shoot()

    def _move_targets(self, dt: float) -> None:
        factor = speed_factor(self.number)
        for index, lane in enumerate(LANES):
            travel = lane.speed * factor * dt
            targets = self.lanes[index]
            for target in targets:
                target.x += lane.direction * travel
            self.lanes[index] = [
                t
                for t in targets
                if -EDGE <= t.x <= WIDTH + EDGE
                and (t.hit_at is None or self.time - t.hit_at < SINK_TIME)
            ]
            self.until_spawn[index] -= travel
            if self.until_spawn[index] <= 0:
                self._spawn(index, -EDGE if lane.direction > 0 else WIDTH + EDGE)

    def _spawn(self, index: int, x: float) -> None:
        lane = LANES[index]
        white = self.rng.random() < white_chance(self.number)
        colour = WHITE if white else self.rng.choice(self._colours(lane))
        self.lanes[index].append(Target(x, colour, self.rng.uniform(0, math.tau)))
        self.until_spawn[index] = self.rng.uniform(*lane.gap)

    @staticmethod
    def _colours(lane: Lane) -> tuple[str, ...]:
        return COLOURS[:2] if lane.shape is DUCK else COLOURS[2:]

    # --- geometry -----------------------------------------------------------------

    def target_y(self, index: int, target: Target) -> float:
        """Where a target's centre is drawn: bobbing, and sinking once hit."""
        lane = LANES[index]
        y = lane.y + lane.bob * math.sin(2.2 * self.time + target.phase)
        if target.hit_at is not None:
            y += SINK_DEPTH * min(1.0, (self.time - target.hit_at) / SINK_TIME)
        return y

    def landing_x(self, index: int) -> float:
        """Where a shot at the crosshair lands in lane `index`, after the wind."""
        return self.crosshair.x + self.wind.value * LANES[index].drift

    def circle(self, index: int, target: Target, circle: Circle) -> Circle:
        """A shape circle placed on the screen: mirrored for targets moving left."""
        dx, dy, r = circle
        return target.x + dx * LANES[index].direction, self.target_y(index, target) + dy, r

    @staticmethod
    def _inside(x: float, y: float, circle: Circle) -> bool:
        cx, cy, r = circle
        return (x - cx) ** 2 + (y - cy) ** 2 <= r * r

    # --- shooting -------------------------------------------------------------------

    def _shoot(self) -> None:
        y = self.crosshair.y
        for index in reversed(range(len(LANES))):  # front lane first: it is in the way
            lane = LANES[index]
            x = self.landing_x(index)
            if y >= lane.cover_y:  # into the grass / water in front of this lane
                self._miss(x, y)
                return
            if not CURTAIN_X <= x <= WIDTH - CURTAIN_X:
                continue  # blown behind a curtain: can't hit this lane here
            for target in self.lanes[index]:
                if target.hit_at is None and self._hits(index, target, x, y):
                    self._hit(index, target, x, y)
                    return
        self._miss(self.landing_x(0), y)  # into the back wall

    def _hits(self, index: int, target: Target, x: float, y: float) -> bool:
        body = LANES[index].shape.body
        return any(self._inside(x, y, self.circle(index, target, c)) for c in body)

    def _hit(self, index: int, target: Target, x: float, y: float) -> None:
        target.hit_at = self.time
        if target.colour == WHITE:
            self.time_left = max(0.0, self.time_left - WHITE_PENALTY)
            self.chain_colour, self.chain = None, 0
            self.shots.append(Shot(x, y, "white"))
            return
        if target.colour == self.chain_colour:
            self.chain += 1
        else:
            self.chain_colour, self.chain = target.colour, 1
        shape = LANES[index].shape
        bullseye = self._inside(x, y, self.circle(index, target, shape.bullseye))
        points = shape.points * (2 if bullseye else 1) * self.multiplier
        self.score += points
        self.total += points
        self.shots.append(Shot(x, y, "bullseye" if bullseye else "hit", points, self.multiplier))

    def _miss(self, x: float, y: float) -> None:
        self.chain_colour, self.chain = None, 0
        self.shots.append(Shot(x, y, "miss"))
