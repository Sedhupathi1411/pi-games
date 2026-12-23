"""Broadside rules: cannons only fire out of the sides, so you have to sail alongside an
enemy to hit it. Sink every ship and fort to clear the level. Pure Python, no pygame.

Units are screen pixels (tiles are 32px: the 64px art at half size) and seconds. Angles are
radians on screen: 0 points east (right), pi/2 points south (down), so turning by a
positive angle turns clockwise.

A level file (levels/*.txt, parsed by engine.tilemap) starts with a header:
    name = Calm Waters              shown on the level select card
    about = Two sloops ...          one line on the level's idea, shown when selected
    heading = e                     where the player starts pointing: n / e / s / w
then a blank line and the map.

Map legend:
    .  open sea      #  sand island     %  grassy island    t  palm tree (part of an island)
    o  rock          F  fort (part of an island; place it on the coast)
    P  player start  s  sloop           f  frigate          d  dinghy (rams you)
Islands must be rectangles: the art has no inside corners. `islands()` checks it.
"""

import math
from collections.abc import Iterator
from dataclasses import dataclass
from enum import Enum

from pigames.engine.tilemap import TileMap

TILE = 32
STEP = 1 / 120  # simulation substep
THINK_EVERY = 0.1  # enemies rethink their course this often

SAND, GRASS, PALM, FORT, ROCK = "#", "%", "t", "F", "o"
LAND = SAND + GRASS + PALM + FORT
ROCK_INSET = 7  # rock art fills only the middle of its tile

STEADY = 0.04  # radians off course that nobody corrects

BALL_SPEED = 230
BALL_LIFE = 0.75  # ~170px of range
BALL_RADIUS = 3
GROUND_SPEED = 45  # hitting the shore faster than this costs hull
GROUND_BOUNCE = 30  # ...and pushes the ship back at this speed
GROUND_COOLDOWN = 1.0
FIRE_BUFFER = 0.2  # a press this early before the guns are loaded still fires

WAKE_RANGE = 250  # sleeping enemies wake when the player comes this close (or shoots them)
ENGAGE_RANGE = 170  # from here a ship turns side-on instead of heading straight in
TOO_CLOSE = 70  # ...and closer than this it turns away to open the distance
FIRE_ARC = 0.22  # an enemy fires when its target is this close (radians) to straight abeam
FIRE_RANGE = BALL_SPEED * BALL_LIFE * 0.85
ENEMY_LEAD = 0.6  # enemy gunners under-lead: a ship that changes course is hard to hit
PROBE = 56  # enemies look this far ahead for land
IDLE_SPEED = 22  # sleeping ships drift slowly ahead; so does any ship nearing land

RAM_DAMAGE = 2
CREW_REPAIR = 2
CREW_REACH = 12  # pick up survivors this close to the hull

FORT_HULL = 6
FORT_RADIUS = 18  # reaches past its tile's edge, so a ball meets it before the shore
FORT_RANGE = 210
FORT_TURN = 1.0
FORT_RELOAD = 2.4
FORT_BALL_SPEED = 200
FORT_BALL_LIFE = FORT_RANGE / FORT_BALL_SPEED * 1.15
FORT_AIM = 0.08

END_DELAY = 1.6  # watch the last ship sink before the result shows
SINK_TIME = 2.5  # a wreck stays on screen this long


class Status(Enum):
    PLAYING = "playing"
    CLEARED = "cleared"
    FAILED = "failed"


@dataclass(frozen=True)
class Spec:
    hull: int
    speeds: tuple[float, ...]  # px/s for each sail setting (enemies use one)
    turns: tuple[float, ...]  # rad/s for each sail setting: less sail, tighter turns
    accel: float
    guns: int  # balls per side per volley
    reload: float
    radius: float  # the hull is three circles of this radius in a line...
    spacing: float  # ...this far apart, measured inside the sprite


SPECS = {
    "player": Spec(10, (40, 75, 110), (2.1, 1.7, 1.25), 70, 3, 1.5, 9, 15),
    "sloop": Spec(4, (62,), (1.3,), 50, 1, 2.4, 9, 15),
    "frigate": Spec(9, (48,), (0.9,), 40, 2, 2.2, 9, 15),
    "dinghy": Spec(1, (85,), (2.2,), 120, 0, 0, 6, 6),
}
START_SAIL = 1
CREWED = {"sloop", "frigate"}  # these leave survivors in the water when they sink


@dataclass(frozen=True)
class Intent:
    """What the player asks for this frame (from the controls)."""

    turn: int = 0  # -1 anticlockwise (left), +1 clockwise (right)
    toward: float | None = None  # or a heading to turn to, by the shortest way
    sail: int = 0  # +1 more sail, -1 less (pressed this frame)
    fire: bool = False  # pressed this frame


NO_INPUT = Intent()


@dataclass
class Ship:
    kind: str
    x: float
    y: float
    heading: float
    hull: int = 0
    speed: float = 0.0
    sail: int = 0
    reload: float = 0.0
    awake: bool = False
    turn: int = 0  # enemies: current helm decision...
    cautious: bool = False  # ...and whether land ahead says slow down
    think: float = 0.0
    ground_cooldown: float = 0.0
    sunk_for: float = 0.0  # seconds since sinking

    def __post_init__(self) -> None:
        if not self.hull:
            self.hull = self.spec.hull

    @property
    def spec(self) -> Spec:
        return SPECS[self.kind]

    @property
    def afloat(self) -> bool:
        return self.hull > 0

    def circles(self, x: float | None = None, y: float | None = None,
                heading: float | None = None) -> Iterator[tuple[float, float]]:  # fmt: skip
        """Centres of the hull circles, at the ship's pose or a trial one."""
        x = self.x if x is None else x
        y = self.y if y is None else y
        heading = self.heading if heading is None else heading
        dx, dy = math.cos(heading), math.sin(heading)
        for offset in (-self.spec.spacing, 0.0, self.spec.spacing):
            yield x + dx * offset, y + dy * offset


@dataclass
class Fort:
    x: float
    y: float
    aim: float
    hull: int = FORT_HULL
    reload: float = FORT_RELOAD / 2

    @property
    def standing(self) -> bool:
        return self.hull > 0


@dataclass
class Ball:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    from_player: bool
    over_land: bool = False  # fort balls are fired from high walls and clear the islands


@dataclass
class Crew:
    x: float
    y: float
    taken: bool = False


@dataclass(frozen=True)
class Event:
    """Something the renderer may want to show: fire, hit, splash, sink, boom, crew, ground."""

    kind: str
    x: float
    y: float
    mine: bool = False  # the player's ship fired, was hit, or sank


@dataclass(frozen=True)
class Island:
    col: int
    row: int
    w: int
    h: int
    grassy: bool


def islands(level: TileMap) -> list[Island]:
    """Every island as a rectangle of tiles. Raises ValueError if one isn't a rectangle."""
    seen: set[tuple[int, int]] = set()
    found = []
    for col, row, _ in level.find(LAND):
        if (col, row) in seen:
            continue
        cells, todo = set(), [(col, row)]
        while todo:
            c, r = todo.pop()
            if (c, r) in cells or level.at(c, r) not in LAND:
                continue
            cells.add((c, r))
            todo += [(c + 1, r), (c - 1, r), (c, r + 1), (c, r - 1)]
        seen |= cells
        cols = [c for c, _ in cells]
        rows = [r for _, r in cells]
        left, top = min(cols), min(rows)
        w, h = max(cols) - left + 1, max(rows) - top + 1
        if len(cells) != w * h or w < 2 or h < 2:
            raise ValueError(f"island at ({left}, {top}) must be a rectangle of 2x2 or more")
        grassy = any(level.at(c, r) == GRASS for c, r in cells)
        found.append(Island(left, top, w, h, grassy))
    return found


def turn_toward(current: float, target: float) -> float:
    """The signed shortest turn from `current` to `target`, in (-pi, pi]."""
    return (target - current + math.pi) % math.tau - math.pi


def velocity(ship: Ship) -> tuple[float, float]:
    return math.cos(ship.heading) * ship.speed, math.sin(ship.heading) * ship.speed


def lead(shooter: Ship, target: Ship, amount: float = 1.0) -> tuple[float, float]:
    """Where the target will be, relative to the shooter, when a ball gets there.

    A ball keeps the shooter's forward speed, so it flies straight out sideways as seen
    from the shooter: lead the target by its velocity relative to the shooter.
    `amount` < 1 under-leads: a gunner who only hits targets that change course slowly.
    """
    dx, dy = target.x - shooter.x, target.y - shooter.y
    flight = math.hypot(dx, dy) / BALL_SPEED * amount
    (svx, svy), (tvx, tvy) = velocity(shooter), velocity(target)
    return dx + (tvx - svx) * flight, dy + (tvy - svy) * flight


def off_beam(shooter: Ship, target: Ship, amount: float = 1.0) -> float:
    """How far (radians) from straight abeam the target will be when a ball gets there."""
    dx, dy = lead(shooter, target, amount)
    return abs(abs(turn_toward(shooter.heading, math.atan2(dy, dx))) - math.pi / 2)


HEADINGS = {"n": -math.pi / 2, "e": 0.0, "s": math.pi / 2, "w": math.pi}


class World:
    def __init__(self, level: TileMap) -> None:
        self.level = level
        self.islands = islands(level)
        # Every solid tile inside the map -> how far its hard edge sits inside the tile.
        self.insets = {(c, r): ROCK_INSET if char == ROCK else 0
                       for c, r, char in level.find(LAND + ROCK)}  # fmt: skip
        self.width, self.height = level.width * TILE, level.height * TILE
        (start,) = [(c, r) for c, r, _ in level.find("P")]
        heading = HEADINGS[level.header.get("heading", "e")]
        self.player = Ship("player", *_centre(*start), heading, sail=START_SAIL)
        kinds = {"s": "sloop", "f": "frigate", "d": "dinghy"}
        self.enemies = []
        for col, row, char in level.find("sfd"):
            x, y = _centre(col, row)
            facing = math.atan2(self.player.y - y, self.player.x - x)
            self.enemies.append(Ship(kinds[char], x, y, facing))
        self.forts = [Fort(*_centre(c, r), 0.0) for c, r, _ in level.find(FORT)]
        for fort in self.forts:
            fort.aim = math.atan2(self.player.y - fort.y, self.player.x - fort.x)
        self.balls: list[Ball] = []
        self.crew: list[Crew] = []
        self.events: list[Event] = []
        self.status = Status.PLAYING
        self.time = 0.0
        self.ending: Status | None = None  # decided, shown after END_DELAY
        self.end_timer = 0.0
        self.fire_buffer = 0.0

    @property
    def enemies_left(self) -> int:
        afloat = sum(ship.afloat for ship in self.enemies)
        return afloat + sum(fort.standing for fort in self.forts)

    # --- the step -------------------------------------------------------------

    def step(self, dt: float, intent: Intent = NO_INPUT) -> None:
        self.events.clear()
        if self.status is not Status.PLAYING:
            return
        player = self.player
        if player.afloat and self.ending is None:
            player.sail = max(0, min(len(player.spec.speeds) - 1, player.sail + intent.sail))
            if intent.fire:
                self.fire_buffer = FIRE_BUFFER
        steps = max(1, round(dt / STEP))
        for _ in range(steps):
            self._substep(dt / steps, intent)
        if self.ending is None:
            self.time += dt
            if not player.afloat:
                self.ending = Status.FAILED
            elif self.enemies_left == 0:
                self.ending = Status.CLEARED
        else:
            self.end_timer += dt
            if self.end_timer >= END_DELAY:
                self.status = self.ending

    def _substep(self, dt: float, intent: Intent) -> None:
        player = self.player
        if player.afloat:
            self.fire_buffer = max(0.0, self.fire_buffer - dt)
            if self.fire_buffer and player.reload <= 0 and self.ending is None:
                self.fire_buffer = 0.0
                self._fire(player)
            turn = intent.turn if self.ending is None else 0
            if intent.toward is not None and self.ending is None:
                error = turn_toward(player.heading, intent.toward)
                turn = 0 if abs(error) < STEADY else 1 if error > 0 else -1
            self._sail(player, dt, turn, player.spec.speeds[player.sail])
        for ship in self.enemies:
            if ship.afloat:
                self._enemy(ship, dt)
        for fort in self.forts:
            if fort.standing:
                self._fort(fort, dt)
        self._ships_collide()
        self._move_balls(dt)
        self._pick_up_crew()
        for ship in (player, *self.enemies):
            if not ship.afloat:
                ship.sunk_for += dt
                ship.speed = max(0.0, ship.speed - 60 * dt)
        self.enemies = [s for s in self.enemies if s.afloat or s.sunk_for < SINK_TIME]

    # --- sailing --------------------------------------------------------------

    def _sail(self, ship: Ship, dt: float, turn: int, target: float) -> None:
        spec = ship.spec
        ship.reload = max(0.0, ship.reload - dt)
        ship.ground_cooldown = max(0.0, ship.ground_cooldown - dt)
        change = spec.accel * dt
        ship.speed += max(-change, min(change, target - ship.speed))
        if turn:
            rate = spec.turns[min(ship.sail, len(spec.turns) - 1)]
            heading = ship.heading + turn * rate * dt
            if not self._blocked(ship, ship.x, ship.y, heading):
                ship.heading = heading
        vx, vy = math.cos(ship.heading) * ship.speed, math.sin(ship.heading) * ship.speed
        x, y = ship.x + vx * dt, ship.y + vy * dt
        if not self._blocked(ship, x, y, ship.heading):
            ship.x, ship.y = x, y
            return
        # Glide along the shore if only one direction is blocked...
        if abs(vx) > abs(vy) * 0.3 and not self._blocked(ship, x, ship.y, ship.heading):
            ship.x = x
            ship.speed *= 1 - 2 * dt
            return
        if abs(vy) > abs(vx) * 0.3 and not self._blocked(ship, ship.x, y, ship.heading):
            ship.y = y
            ship.speed *= 1 - 2 * dt
            return
        # ...otherwise it's a head-on bump: back off, and a hard one hurts.
        if ship.speed > GROUND_SPEED and not ship.ground_cooldown:
            ship.ground_cooldown = GROUND_COOLDOWN
            bow = list(ship.circles())[-1]
            self.events.append(Event("ground", *bow, ship is self.player))
            self._damage(ship, 1)
        ship.speed = -GROUND_BOUNCE

    def solid(self, col: int, row: int) -> bool:
        """Land, rock or outside the map."""
        if not (0 <= col < self.level.width and 0 <= row < self.level.height):
            return True
        return (col, row) in self.insets

    def land_at(self, x: float, y: float, radius: float = 0.0) -> bool:
        """Does a circle at (x, y) touch land, a rock or the edge of the map?"""
        for row in range(math.floor((y - radius) / TILE), math.floor((y + radius) / TILE) + 1):
            for col in range(math.floor((x - radius) / TILE),
                             math.floor((x + radius) / TILE) + 1):  # fmt: skip
                if not self.solid(col, row):
                    continue
                inset = self.insets.get((col, row), 0)
                left, top = col * TILE + inset, row * TILE + inset
                right, bottom = (col + 1) * TILE - inset, (row + 1) * TILE - inset
                if radius == 0:
                    if left <= x < right and top <= y < bottom:
                        return True
                    continue
                nx, ny = min(max(x, left), right), min(max(y, top), bottom)
                if (nx - x) ** 2 + (ny - y) ** 2 < radius * radius:
                    return True
        return False

    def _blocked(self, ship: Ship, x: float, y: float, heading: float) -> bool:
        radius = ship.spec.radius
        return any(self.land_at(cx, cy, radius) for cx, cy in ship.circles(x, y, heading))

    def _ships_collide(self) -> None:
        """Ships push each other apart; a dinghy that touches the player blows up."""
        ships = [s for s in (self.player, *self.enemies) if s.afloat]
        for i, a in enumerate(ships):
            for b in ships[i + 1 :]:
                if abs(a.x - b.x) > 64 or abs(a.y - b.y) > 64:
                    continue
                push = self._overlap(a, b)
                if push is None:
                    continue
                if a is self.player and b.kind == "dinghy":
                    b.hull = 0
                    self.events.append(Event("boom", b.x, b.y))
                    self._damage(a, RAM_DAMAGE)
                    continue
                px, py = push
                for ship, sign in ((a, -0.5), (b, 0.5)):
                    x, y = ship.x + px * sign, ship.y + py * sign
                    if not self._blocked(ship, x, y, ship.heading):
                        ship.x, ship.y = x, y

    @staticmethod
    def _overlap(a: Ship, b: Ship) -> tuple[float, float] | None:
        """How far to push b off a (as a vector), or None if they don't touch."""
        reach = a.spec.radius + b.spec.radius
        for ax, ay in a.circles():
            for bx, by in b.circles():
                dx, dy = bx - ax, by - ay
                dist = math.hypot(dx, dy)
                if dist < reach:
                    if dist == 0:
                        return reach, 0.0
                    depth = reach - dist
                    return dx / dist * depth, dy / dist * depth
        return None

    # --- guns -----------------------------------------------------------------

    def _fire(self, ship: Ship) -> None:
        """A volley out of both sides, the balls spread along the hull."""
        spec = ship.spec
        ship.reload = spec.reload
        fx, fy = math.cos(ship.heading), math.sin(ship.heading)
        spread = spec.spacing * 1.6
        offsets = [spread * (i / (spec.guns - 1) - 0.5) if spec.guns > 1 else 0.0
                   for i in range(spec.guns)]  # fmt: skip
        for side in (-1, 1):
            sx, sy = -fy * side, fx * side  # unit vector out of this side
            for offset in offsets:
                x = ship.x + fx * offset + sx * spec.radius
                y = ship.y + fy * offset + sy * spec.radius
                vx = sx * BALL_SPEED + fx * ship.speed
                vy = sy * BALL_SPEED + fy * ship.speed
                self.balls.append(Ball(x, y, vx, vy, BALL_LIFE, ship is self.player))
            self.events.append(
                Event(
                    "fire",
                    ship.x + sx * spec.radius,
                    ship.y + sy * spec.radius,
                    ship is self.player,
                )
            )

    def _move_balls(self, dt: float) -> None:
        kept = []
        for ball in self.balls:
            ball.x += ball.vx * dt
            ball.y += ball.vy * dt
            ball.life -= dt
            if self._ball_hits(ball):
                continue
            if not ball.over_land and self.land_at(ball.x, ball.y):
                self.events.append(Event("thud", ball.x, ball.y))
                continue
            if ball.life <= 0:
                self.events.append(Event("splash", ball.x, ball.y))
                continue
            kept.append(ball)
        self.balls = kept

    def _ball_hits(self, ball: Ball) -> bool:
        targets = [s for s in self.enemies if s.afloat] if ball.from_player else [self.player]
        for ship in targets:
            if not ship.afloat:
                continue
            reach = (ship.spec.radius + BALL_RADIUS) ** 2
            if any((cx - ball.x) ** 2 + (cy - ball.y) ** 2 < reach for cx, cy in ship.circles()):
                self.events.append(Event("hit", ball.x, ball.y, ship is self.player))
                ship.awake = True
                self._damage(ship, 1)
                return True
        if ball.from_player:
            for fort in self.forts:
                reach = (FORT_RADIUS + BALL_RADIUS) ** 2
                if fort.standing and (fort.x - ball.x) ** 2 + (fort.y - ball.y) ** 2 < reach:
                    self.events.append(Event("hit", ball.x, ball.y))
                    fort.hull -= 1
                    if not fort.standing:
                        self.events.append(Event("sink", fort.x, fort.y))
                    return True
        return False

    def _damage(self, ship: Ship, amount: int) -> None:
        if not ship.afloat:
            return
        ship.hull = max(0, ship.hull - amount)
        if ship.afloat:
            return
        self.events.append(Event("sink", ship.x, ship.y, ship is self.player))
        if ship.kind in CREWED:
            self.crew.append(Crew(ship.x, ship.y))

    def _pick_up_crew(self) -> None:
        player = self.player
        if not player.afloat:
            return
        reach = (player.spec.radius + CREW_REACH) ** 2
        for crew in self.crew:
            if crew.taken:
                continue
            if any((cx - crew.x) ** 2 + (cy - crew.y) ** 2 < reach for cx, cy in player.circles()):
                crew.taken = True
                player.hull = min(player.spec.hull, player.hull + CREW_REPAIR)
                self.events.append(Event("crew", crew.x, crew.y))

    # --- enemies --------------------------------------------------------------

    def _enemy(self, ship: Ship, dt: float) -> None:
        player = self.player
        dx, dy = player.x - ship.x, player.y - ship.y
        distance = math.hypot(dx, dy)
        if player.afloat and distance < WAKE_RANGE:
            ship.awake = True
        hunting = ship.awake and player.afloat
        ship.think -= dt
        if ship.think <= 0:
            ship.think = THINK_EVERY
            ship.turn = self._helm(ship, dx, dy, distance, hunting)
        target = ship.spec.speeds[0] if hunting and not ship.cautious else IDLE_SPEED
        self._sail(ship, dt, ship.turn, target)
        ready = hunting and ship.spec.guns and not ship.reload and distance < FIRE_RANGE
        if ready and off_beam(ship, player, ENEMY_LEAD) < FIRE_ARC:
            self._fire(ship)

    def _helm(self, ship: Ship, dx: float, dy: float, distance: float, hunting: bool) -> int:
        """Which way to turn: avoid land first, then line up on the player."""
        clear = {side: not self._land_ahead(ship, ship.heading + side * 0.6) for side in (-1, 0, 1)}
        ship.cautious = not clear[0]
        if not clear[0]:
            if clear[-1] != clear[1]:
                return -1 if clear[-1] else 1
            return 1  # both or neither side free: pick one and commit
        if not hunting:
            return 0
        bearing = math.atan2(dy, dx)
        if ship.kind == "dinghy" or distance > ENGAGE_RANGE:
            desired = bearing
        elif distance < TOO_CLOSE:
            desired = bearing + math.pi
        else:  # side-on to where the player will be: whichever beam is closer
            ahead = math.atan2(*reversed(lead(ship, self.player)))
            desired = min(
                (ahead - math.pi / 2, ahead + math.pi / 2),
                key=lambda a: abs(turn_toward(ship.heading, a)),
            )
        error = turn_toward(ship.heading, desired)
        if abs(error) < 0.08:
            return 0
        side = 1 if error > 0 else -1
        return side if clear[side] else 0

    def _land_ahead(self, ship: Ship, heading: float) -> bool:
        """Land within PROBE of the bow in this direction? Two looks, so rocks can't hide
        between them."""
        dx, dy = math.cos(heading), math.sin(heading)
        for look in (PROBE / 2, PROBE):
            reach = look + ship.spec.spacing
            if self.land_at(ship.x + dx * reach, ship.y + dy * reach, ship.spec.radius):
                return True
        return False

    def _fort(self, fort: Fort, dt: float) -> None:
        player = self.player
        fort.reload = max(0.0, fort.reload - dt)
        if not player.afloat:
            return
        distance = math.hypot(player.x - fort.x, player.y - fort.y)
        if distance > FORT_RANGE * 1.3:
            return
        # Lead the target: aim where the player will be when the ball arrives.
        flight = distance / FORT_BALL_SPEED * ENEMY_LEAD
        tx = player.x + math.cos(player.heading) * player.speed * flight
        ty = player.y + math.sin(player.heading) * player.speed * flight
        error = turn_toward(fort.aim, math.atan2(ty - fort.y, tx - fort.x))
        step = FORT_TURN * dt
        fort.aim += max(-step, min(step, error))
        if distance < FORT_RANGE and abs(error) < FORT_AIM and not fort.reload:
            fort.reload = FORT_RELOAD
            ax, ay = math.cos(fort.aim), math.sin(fort.aim)
            x, y = fort.x + ax * 14, fort.y + ay * 14
            vx, vy = ax * FORT_BALL_SPEED, ay * FORT_BALL_SPEED
            self.balls.append(Ball(x, y, vx, vy, FORT_BALL_LIFE, False, over_land=True))
            self.events.append(Event("fire", x, y))


def _centre(col: int, row: int) -> tuple[float, float]:
    return (col + 0.5) * TILE, (row + 0.5) * TILE
