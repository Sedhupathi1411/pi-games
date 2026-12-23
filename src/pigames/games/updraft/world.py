"""Updraft's rules: pure Python, no pygame, so every rule is unit-testable.

Coordinates are screen pixels (640x360, y grows downwards). The plane stays at a
fixed x; the world scrolls left past it.
"""

import math
import random
from dataclasses import dataclass, field

from pigames.config import HEIGHT, WIDTH

GROUND_Y = HEIGHT - 26  # where the hills of the ground strip start; touching it crashes

PLANE_X = 150
PLANE_RADIUS = 12  # hitbox circle, inside the fuselage: wings, tail and wheels stick out
# of it, so scratches are forgiven and empty sprite pixels (3%) never cause ghost hits

GRAVITY = 900.0  # px/s^2
FLAP_SPEED = -270.0  # vertical speed right after a tap
MAX_FALL = 320.0
GLIDE_GRAVITY = 0.3  # gravity multiplier while holding and falling
GLIDE_MAX_FALL = 90.0

SPEED_START, SPEED_MAX = 150.0, 270.0  # scroll speed, px/s
SPEED_GAIN = 2.5  # px/s gained per second flown
CORRIDOR_START, CORRIDOR_MIN = 150.0, 105.0  # gap between facing spires
CORRIDOR_SHRINK = 0.6  # px narrower per second flown
GATE_SPACING = (230.0, 300.0)  # px between gates

# Rock sprites (assets.toml builds them at this size). Their tip sits at 61% of the width.
ROCK_WIDTH, ROCK_HEIGHT = 81, 180
ROCK_TIP = 0.61
BOTTOM_TIP_RANGE = (GROUND_Y - ROCK_HEIGHT + 10, GROUND_Y - 50)  # base stays hidden in ground
TOP_TIP_RANGE = (50, ROCK_HEIGHT - 10)  # base stays above the screen

STAR_RADIUS = 10
STAR_CHANCE = 0.6
STAR_VALUES = {"Bronze": 1, "Silver": 2, "Gold": 3}
STAR_WEIGHTS = {"Bronze": 6, "Silver": 3, "Gold": 1}

Point = tuple[float, float]
Triangle = tuple[Point, Point, Point]


@dataclass
class Star:
    y: float
    kind: str  # Bronze / Silver / Gold

    @property
    def value(self) -> int:
        return STAR_VALUES[self.kind]


@dataclass
class Gate:
    """A column of obstacles: a spire from the ground, from the sky, or both."""

    x: float  # left edge of the rocks
    top_tip: float | None = None
    bottom_tip: float | None = None
    star: Star | None = None
    passed: bool = False

    @property
    def tip_x(self) -> float:
        return self.x + ROCK_WIDTH * ROCK_TIP

    def triangles(self) -> list[Triangle]:
        right = self.x + ROCK_WIDTH
        shapes: list[Triangle] = []
        if self.bottom_tip is not None:
            base = self.bottom_tip + ROCK_HEIGHT
            shapes.append(((self.x, base), (right, base), (self.tip_x, self.bottom_tip)))
        if self.top_tip is not None:
            base = self.top_tip - ROCK_HEIGHT
            shapes.append(((self.x, base), (right, base), (self.tip_x, self.top_tip)))
        return shapes


@dataclass
class World:
    rng: random.Random = field(default_factory=random.Random)
    y: float = HEIGHT / 2
    vy: float = 0.0
    time: float = 0.0
    distance: float = 0.0
    score: int = 0
    alive: bool = True
    gates: list[Gate] = field(default_factory=list)
    until_next_gate: float = WIDTH * 0.6  # a calm start
    events: list[str] = field(default_factory=list)  # gate, star, gold, crash: in the last step

    @property
    def speed(self) -> float:
        return min(SPEED_MAX, SPEED_START + SPEED_GAIN * self.time)

    @property
    def corridor(self) -> float:
        return max(CORRIDOR_MIN, CORRIDOR_START - CORRIDOR_SHRINK * self.time)

    def step(self, dt: float, *, flap: bool, glide: bool) -> None:
        """Advance by `dt` seconds. `flap`: button just pressed. `glide`: button held."""
        self.events.clear()
        if not self.alive:
            return
        self.time += dt
        self._fly(dt, flap=flap, glide=glide)
        self._scroll(self.speed * dt)
        self._resolve_contacts()

    def _fly(self, dt: float, *, flap: bool, glide: bool) -> None:
        if flap:
            self.vy = FLAP_SPEED
        gliding = glide and self.vy > 0
        self.vy += GRAVITY * (GLIDE_GRAVITY if gliding else 1) * dt
        self.vy = min(self.vy, GLIDE_MAX_FALL if gliding else MAX_FALL)
        self.y += self.vy * dt
        if self.y < PLANE_RADIUS:  # bump the sky, don't die on it
            self.y, self.vy = PLANE_RADIUS, max(self.vy, 0.0)

    def _scroll(self, dx: float) -> None:
        self.distance += dx
        for gate in self.gates:
            gate.x -= dx
        self.gates = [gate for gate in self.gates if gate.x + ROCK_WIDTH > 0]
        self.until_next_gate -= dx
        if self.until_next_gate <= 0:
            self.gates.append(self._new_gate(WIDTH + 10))
            self.until_next_gate += self.rng.uniform(*GATE_SPACING)

    def _resolve_contacts(self) -> None:
        plane = (PLANE_X, self.y)
        if self.y + PLANE_RADIUS >= GROUND_Y:
            self.alive = False
        for gate in self.gates:
            if any(circle_hits_triangle(plane, PLANE_RADIUS, t) for t in gate.triangles()):
                self.alive = False
            star = gate.star
            if star and math.dist(plane, (gate.tip_x, star.y)) <= PLANE_RADIUS + STAR_RADIUS:
                self.score += star.value
                self.events.append("gold" if star.kind == "Gold" else "star")
                gate.star = None
            if not gate.passed and gate.x + ROCK_WIDTH < PLANE_X - PLANE_RADIUS:
                gate.passed = True
                self.score += 1
                self.events.append("gate")
        if not self.alive:
            self.events.append("crash")

    def _new_gate(self, x: float) -> Gate:
        kind = self.rng.choices(["both", "bottom", "top"], weights=[2, 1, 1])[0]
        gate = Gate(x)
        if kind == "both":
            # pick the gap's centre so both tips land inside their ranges unclamped
            half = self.corridor / 2
            low = max(TOP_TIP_RANGE[0] + half, BOTTOM_TIP_RANGE[0] - half)
            high = min(BOTTOM_TIP_RANGE[1] - half, TOP_TIP_RANGE[1] + half)
            star_y = self.rng.uniform(low, high)
            gate.top_tip, gate.bottom_tip = star_y - half, star_y + half
        elif kind == "bottom":
            gate.bottom_tip = self.rng.uniform(*BOTTOM_TIP_RANGE)
            star_y = gate.bottom_tip - 45
        else:
            gate.top_tip = self.rng.uniform(*TOP_TIP_RANGE)
            star_y = gate.top_tip + 45
        if self.rng.random() < STAR_CHANCE:
            kinds, weights = zip(*STAR_WEIGHTS.items(), strict=True)
            gate.star = Star(star_y, self.rng.choices(kinds, weights=weights)[0])
        return gate


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def circle_hits_triangle(center: Point, radius: float, triangle: Triangle) -> bool:
    a, b, c = triangle
    if _inside(center, triangle):
        return True
    return any(_segment_distance(center, p, q) <= radius for p, q in ((a, b), (b, c), (c, a)))


def _inside(p: Point, triangle: Triangle) -> bool:
    a, b, c = triangle
    d1, d2, d3 = _cross(a, b, p), _cross(b, c, p), _cross(c, a, p)
    has_negative = d1 < 0 or d2 < 0 or d3 < 0
    has_positive = d1 > 0 or d2 > 0 or d3 > 0
    return not (has_negative and has_positive)


def _cross(a: Point, b: Point, p: Point) -> float:
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def _segment_distance(p: Point, a: Point, b: Point) -> float:
    ax, ay = b[0] - a[0], b[1] - a[1]
    length_sq = ax * ax + ay * ay
    t = clamp(((p[0] - a[0]) * ax + (p[1] - a[1]) * ay) / length_sq, 0.0, 1.0)
    return math.dist(p, (a[0] + t * ax, a[1] + t * ay))
