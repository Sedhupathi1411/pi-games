"""Latchkey rules: run, jump, carry the key to the door. Pure Python, no pygame.

Units are screen pixels (tiles are 36px: the 18px art drawn at 2x) and seconds.

A level file (levels/*.txt, parsed by engine.tilemap) starts with a header:
    name = Hollow                   shown on the level select card
    theme = grass                   grass / sand / snow: tiles, platforms, background
    about = The door is on the ...  one line on the level's idea, shown when selected
then a blank line and the map.

Map legend:
    #  ground          =  one-way platform   H  ladder        ^  spikes      ~  water
    P  player start    K  key                D  door (bottom) f  checkpoint flag
    c  coin            G  gem (3 per level)  h  heart         s  spring
    w  walker          b  bat (flies left/right)
    o  spike ball (up/down)                  x  spike ball (left/right)
Anything else (plants, signs, fences) is decoration: the renderer draws it, rules ignore it.
"""

import math
from dataclasses import dataclass, field
from enum import Enum

from pigames.engine.tilemap import Box, TileMap, move

TILE = 36
STEP = 1 / 120  # physics substep: nothing moves more than a few px per step

# Player feel. Jump height ~3.5 tiles, so 3-tile steps are comfortable; gaps up to ~4.
PLAYER_W, PLAYER_H = 26, 40  # inside the 48px sprite: forgive scrapes
RUN_SPEED = 200
GROUND_ACCEL, GROUND_DECEL, AIR_ACCEL = 1800, 2400, 1100
GRAVITY = 1800
MAX_FALL = 720
JUMP_SPEED = 680
JUMP_CUT = 0.45  # releasing jump early keeps this much of the upward speed
COYOTE_TIME = 0.1  # can still jump this long after running off a ledge
JUMP_BUFFER = 0.12  # a press this early before landing still jumps
CLIMB_SPEED = 130
SPRING_SPEED = 980  # ~7.5 tiles high
STOMP_BOUNCE = 420
HURT_KNOCKBACK = (220, 380)  # (sideways, up) px/s
INVULNERABLE_TIME = 1.2
MAX_HEARTS = 3

WALKER_SPEED = 60
BAT_SPEED = 80
BAT_RANGE = 3 * TILE  # flies this far either side of its start
BALL_RANGE = 2 * TILE  # spike balls swing this far either side of their start
BALL_SPEED = 1.8  # radians per second of the swing
KEY_RETURN_SPEED = 360
SQUASH_TIME = 0.4  # a stomped enemy lingers flat for this long

SOLID = "#"
ONE_WAY = "="
LADDER = "H"
SPIKES = "^"
WATER = "~"


class Status(Enum):
    PLAYING = "playing"
    CLEARED = "cleared"
    FAILED = "failed"


@dataclass(frozen=True)
class Intent:
    """What the player is asking for this frame (from the controls)."""

    left: bool = False
    right: bool = False
    up: bool = False
    down: bool = False
    jump: bool = False  # pressed this frame
    jump_held: bool = False


@dataclass
class Player:
    box: Box
    vx: float = 0.0
    vy: float = 0.0
    facing: int = 1  # 1 right, -1 left
    on_ground: bool = False
    climbing: bool = False
    jumping: bool = False  # rising from a jump: releasing the button cuts it short
    coyote: float = 0.0
    buffer: float = 0.0
    invulnerable: float = 0.0


@dataclass
class Enemy:
    kind: str  # "walker", "bat", "ball_v", "ball_h"
    box: Box
    home: tuple[float, float]
    direction: int = -1
    vy: float = 0.0
    phase: float = 0.0
    squashed: float = 0.0  # > 0: stomped, counting down until it disappears
    alive: bool = True

    @property
    def stompable(self) -> bool:
        return self.kind in ("walker", "bat")


@dataclass
class Pickup:
    kind: str  # "coin", "gem", "heart"
    col: int
    row: int
    taken: bool = False

    @property
    def box(self) -> Box:
        return Box(self.col * TILE + 8, self.row * TILE + 8, TILE - 16, TILE - 16)


@dataclass
class Key:
    home: tuple[float, float]  # top-left of its tile
    x: float = 0.0
    y: float = 0.0
    carried: bool = False

    def __post_init__(self) -> None:
        self.x, self.y = self.home

    @property
    def at_home(self) -> bool:
        return not self.carried and (self.x, self.y) == self.home

    @property
    def box(self) -> Box:
        return Box(self.x + 4, self.y + 6, TILE - 8, TILE - 12)


@dataclass
class Spring:
    col: int
    row: int
    pressed: float = 0.0  # seconds left showing the squashed frame

    @property
    def box(self) -> Box:  # the pad, low in the tile
        return Box(self.col * TILE + 2, self.row * TILE + 16, TILE - 4, TILE - 16)


@dataclass
class Flag:
    col: int
    row: int
    active: bool = False

    @property
    def box(self) -> Box:  # pole plus the tile above it
        return Box(self.col * TILE + 6, (self.row - 1) * TILE, TILE - 12, 2 * TILE)


@dataclass
class World:
    level: TileMap
    player: Player = field(init=False)
    key: Key = field(init=False)
    door: Box = field(init=False)
    enemies: list[Enemy] = field(default_factory=list)
    pickups: list[Pickup] = field(default_factory=list)
    springs: list[Spring] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    hearts: int = MAX_HEARTS
    coins: int = 0
    status: Status = Status.PLAYING
    time: float = 0.0
    clock: float = 0.0  # always runs; drives swings and bobbing
    events: list[str] = field(default_factory=list)  # this frame: "jump", "coin", "hurt"...
    checkpoint: tuple[float, float] = (0.0, 0.0)  # where a fall respawns (feet centre)
    _leftover: float = 0.0

    def __post_init__(self) -> None:
        markers = {char: [(c, r) for c, r, _ in self.level.find(char)] for char in "PKD"}
        for char, found in markers.items():
            if len(found) != 1:
                raise ValueError(f"level needs exactly one {char!r}, found {len(found)}")
        (pc, pr), (kc, kr), (dc, dr) = markers["P"][0], markers["K"][0], markers["D"][0]
        self.checkpoint = ((pc + 0.5) * TILE, (pr + 1) * TILE)
        self.player = Player(Box(0, 0, PLAYER_W, PLAYER_H))
        self._place_player(*self.checkpoint)
        self.key = Key((kc * TILE, kr * TILE))
        self.door = Box(dc * TILE + 6, (dr - 1) * TILE + 8, TILE - 12, 2 * TILE - 8)
        kinds = {"c": "coin", "G": "gem", "h": "heart"}
        for col, row, char in self.level.find("cGhswboxf"):
            if char in kinds:
                self.pickups.append(Pickup(kinds[char], col, row))
            elif char == "s":
                self.springs.append(Spring(col, row))
            elif char == "f":
                self.flags.append(Flag(col, row))
            else:
                self.enemies.append(_enemy(char, col, row))

    # --- queries ------------------------------------------------------------

    @property
    def gems(self) -> int:
        return sum(1 for p in self.pickups if p.kind == "gem" and p.taken)

    @property
    def total_gems(self) -> int:
        return sum(1 for p in self.pickups if p.kind == "gem")

    def solid(self, col: int, row: int) -> bool:
        """Ground, plus invisible walls at the level's left and right ends."""
        return col < 0 or col >= self.level.width or self.level.at(col, row) == SOLID

    def one_way(self, col: int, row: int) -> bool:
        """Platforms, and the top rung of a ladder so you can stand on it."""
        char = self.level.at(col, row)
        return char == ONE_WAY or (char == LADDER and self.level.at(col, row - 1) != LADDER)

    # --- simulation -----------------------------------------------------------

    def step(self, dt: float, intent: Intent) -> None:
        """Advance by `dt` seconds in fixed substeps (same result at any frame rate)."""
        self.events.clear()
        self._leftover += min(dt, 0.1)  # after a stall, skip ahead rather than spiral
        first = True
        while self._leftover >= STEP:
            self._leftover -= STEP
            if self.status is Status.PLAYING:
                # Presses count once, in the first substep; held buttons count in every one.
                self._substep(intent if first else _held_only(intent))
                first = False
            self.clock += STEP

    def _substep(self, intent: Intent) -> None:
        self.time += STEP
        self._update_player(intent)
        self._update_enemies()
        self._update_key()
        for spring in self.springs:
            spring.pressed = max(0.0, spring.pressed - STEP)
        self._interact(intent)

    def _update_player(self, intent: Intent) -> None:
        p = self.player
        p.invulnerable = max(0.0, p.invulnerable - STEP)
        p.buffer = JUMP_BUFFER if intent.jump else max(0.0, p.buffer - STEP)
        steer = intent.right - intent.left
        if steer:
            p.facing = steer

        on_ladder = self._ladder_under(p.box)
        # Grab: up only when a ladder is at the body, down also from the top rung.
        grab = (intent.up and self._touches_ladder(p.box)) or intent.down
        if not p.climbing and on_ladder is not None and grab:
            p.climbing, p.vx, p.vy, p.jumping = True, 0.0, 0.0, False
            p.box.x = (on_ladder + 0.5) * TILE - p.box.w / 2

        if p.climbing:
            self._climb(intent)
            return

        target = steer * RUN_SPEED
        accel = (GROUND_ACCEL if steer else GROUND_DECEL) if p.on_ground else AIR_ACCEL
        p.vx = _approach(p.vx, target, accel * STEP)
        p.vy = min(MAX_FALL, p.vy + GRAVITY * STEP)
        p.coyote = COYOTE_TIME if p.on_ground else max(0.0, p.coyote - STEP)
        if p.buffer and p.coyote:
            p.vy, p.buffer, p.coyote, p.jumping = -JUMP_SPEED, 0.0, 0.0, True
            self.events.append("jump")
        if p.jumping and (p.vy >= 0 or not intent.jump_held):
            if p.vy < 0:
                p.vy *= JUMP_CUT
            p.jumping = False

        one_way = None if intent.down else self.one_way  # hold down to drop through
        hit = move(p.box, p.vx * STEP, p.vy * STEP, TILE, self.solid, one_way=one_way)
        if hit.left or hit.right:
            p.vx = 0.0
        if hit.up or hit.down:
            p.vy = 0.0
        p.on_ground = hit.down

    def _climb(self, intent: Intent) -> None:
        p = self.player
        if intent.jump:
            p.climbing, p.vy, p.jumping = False, -JUMP_SPEED * 0.8, True
            self.events.append("jump")
            return
        p.vx = (intent.right - intent.left) * CLIMB_SPEED * 0.6
        p.vy = (intent.down - intent.up) * CLIMB_SPEED
        hit = move(p.box, p.vx * STEP, p.vy * STEP, TILE, self.solid)
        p.on_ground = hit.down
        top = self._ladder_top_below(p.box)
        if top is not None and intent.up and p.box.bottom <= top:
            p.box.y = top - p.box.h  # climbed out: stand on the top rung
            p.climbing, p.vy = False, 0.0
        elif hit.down or not self._touches_ladder(p.box):
            p.climbing = False

    def _ladder_under(self, box: Box) -> int | None:
        """Column of a ladder at the body, or right below the feet (to climb down)."""
        feet = Box(box.x + box.w / 2 - 1, box.y, 2, box.h + 2)
        for col, row in feet.tiles(TILE):
            if self.level.at(col, row) == LADDER:
                return col
        return None

    def _touches_ladder(self, box: Box) -> bool:
        center = Box(box.x + box.w / 2 - 1, box.y, 2, box.h)
        return any(self.level.at(c, r) == LADDER for c, r in center.tiles(TILE))

    def _ladder_top_below(self, box: Box) -> float | None:
        """y of the top of the ladder the player is on, if they are at its top section."""
        col = math.floor(box.center[0] / TILE)
        row = math.floor((box.bottom - 1) / TILE)
        for r in (row, row + 1):
            if self.level.at(col, r) == LADDER and self.level.at(col, r - 1) != LADDER:
                return float(r * TILE)
        return None

    def _update_enemies(self) -> None:
        for enemy in self.enemies:
            if not enemy.alive:
                continue
            if enemy.squashed:
                enemy.squashed = max(0.0, enemy.squashed - STEP)
                enemy.alive = enemy.squashed > 0
            elif enemy.kind == "walker":
                self._walk(enemy)
            elif enemy.kind == "bat":
                box = enemy.box
                box.x += enemy.direction * BAT_SPEED * STEP
                home_x, home_y = enemy.home
                if abs(box.x - home_x) > BAT_RANGE or self.solid(
                    math.floor((box.x if enemy.direction < 0 else box.right) / TILE),
                    math.floor(box.center[1] / TILE),
                ):
                    enemy.direction *= -1
                    box.x = max(home_x - BAT_RANGE, min(home_x + BAT_RANGE, box.x))
                box.y = home_y + 6 * math.sin(self.clock * 5 + enemy.phase)
            else:
                swing = BALL_RANGE * math.sin(self.clock * BALL_SPEED + enemy.phase)
                home_x, home_y = enemy.home
                if enemy.kind == "ball_v":
                    enemy.box.y = home_y + swing
                else:
                    enemy.box.x = home_x + swing

    def _walk(self, enemy: Enemy) -> None:
        box = enemy.box
        enemy.vy = min(MAX_FALL, enemy.vy + GRAVITY * STEP)
        dx = enemy.direction * WALKER_SPEED * STEP
        hit = move(box, dx, enemy.vy * STEP, TILE, self.solid, one_way=self.one_way)
        if hit.down:
            enemy.vy = 0.0
            ahead = box.right + 1 if enemy.direction > 0 else box.x - 1
            col, below = math.floor(ahead / TILE), math.floor(box.bottom / TILE)
            hazard = self.level.at(col, below - 1) in SPIKES + WATER
            if not (self.solid(col, below) or self.one_way(col, below)) or hazard:
                enemy.direction *= -1  # turn at ledges instead of walking off
        if hit.left or hit.right:
            enemy.direction *= -1
        if box.y > self.level.height * TILE:
            enemy.alive = False

    def _update_key(self) -> None:
        key = self.key
        if key.carried:
            p = self.player.box
            key.x, key.y = p.center[0] - TILE / 2, p.y - TILE + 4
        elif not key.at_home:  # floats home after being dropped
            hx, hy = key.home
            dx, dy = hx - key.x, hy - key.y
            dist = math.hypot(dx, dy)
            reach = KEY_RETURN_SPEED * STEP
            if dist <= reach:
                key.x, key.y = hx, hy
            else:
                key.x += dx / dist * reach
                key.y += dy / dist * reach

    def _interact(self, intent: Intent) -> None:
        p = self.player
        box = p.box
        if box.y > self.level.height * TILE or self._in_water(box):
            self._lose_heart(fell=True)
            return
        if self._on_spikes(box):
            self._hurt()
        self._touch_enemies(intent)
        self._collect()
        self._touch_springs_and_flags()
        if self.key.at_home and box.overlaps(self.key.box):
            self.key.carried = True
            self.events.append("key")
        if self.key.carried and box.overlaps(self.door):
            self.status = Status.CLEARED
            self.events.append("cleared")

    def _touch_enemies(self, intent: Intent) -> None:
        p, box = self.player, self.player.box
        for enemy in self.enemies:
            if not enemy.alive or enemy.squashed or not box.overlaps(_hitbox(enemy)):
                continue
            # A stomp: falling, with the feet near the enemy's top.
            if enemy.stompable and p.vy > 0 and box.bottom <= enemy.box.y + 14:
                enemy.squashed = SQUASH_TIME
                p.vy = -(JUMP_SPEED if intent.jump_held else STOMP_BOUNCE)
                p.jumping = intent.jump_held
                self.events.append("stomp")
            else:
                self._hurt(push_from=enemy.box.center[0])

    def _collect(self) -> None:
        for pickup in self.pickups:
            if not pickup.taken and self.player.box.overlaps(pickup.box):
                if pickup.kind == "heart" and self.hearts == MAX_HEARTS:
                    continue  # leave it for later
                pickup.taken = True
                if pickup.kind == "coin":
                    self.coins += 1
                elif pickup.kind == "heart":
                    self.hearts += 1
                self.events.append(pickup.kind)

    def _touch_springs_and_flags(self) -> None:
        p, box = self.player, self.player.box
        for spring in self.springs:
            if p.vy >= 0 and box.overlaps(spring.box):  # landing or walking onto the pad
                p.vy, p.jumping, p.climbing = -SPRING_SPEED, False, False
                spring.pressed = 0.25
                self.events.append("spring")
        for flag in self.flags:
            if not flag.active and box.overlaps(flag.box):
                for other in self.flags:
                    other.active = other is flag
                self.checkpoint = ((flag.col + 0.5) * TILE, (flag.row + 1) * TILE)
                self.events.append("checkpoint")

    def _in_water(self, box: Box) -> bool:
        feet = Box(box.x + 4, box.bottom - 10, box.w - 8, 8)
        return any(self.level.at(c, r) == WATER for c, r in feet.tiles(TILE))

    def _on_spikes(self, box: Box) -> bool:
        for col, row in box.tiles(TILE):
            if self.level.at(col, row) == SPIKES:
                spikes = Box(col * TILE + 4, row * TILE + TILE / 2 + 4, TILE - 8, TILE / 2 - 4)
                if box.overlaps(spikes):
                    return True
        return False

    def _hurt(self, push_from: float | None = None) -> None:
        p = self.player
        if p.invulnerable:
            return
        side = -p.facing if push_from is None else (1 if p.box.center[0] >= push_from else -1)
        p.vx, p.vy = side * HURT_KNOCKBACK[0], -HURT_KNOCKBACK[1]
        p.climbing = p.jumping = False
        self._lose_heart(fell=False)

    def _lose_heart(self, *, fell: bool) -> None:
        self.hearts -= 1
        self.key.carried = False  # dropped: it floats back to where it was found
        self.player.invulnerable = INVULNERABLE_TIME
        self.events.append("hurt")
        if self.hearts <= 0:
            self.status = Status.FAILED
            self.events.append("failed")
        elif fell:
            self._place_player(*self.checkpoint)

    def _place_player(self, x: float, feet: float) -> None:
        p = self.player
        p.box.x, p.box.y = x - p.box.w / 2, feet - p.box.h
        p.vx = p.vy = 0.0
        p.climbing = p.jumping = False


def _enemy(char: str, col: int, row: int) -> Enemy:
    """Spawn an enemy standing in (walkers) or centred on (the rest) its map tile."""
    x, y = col * TILE, row * TILE
    if char == "w":
        box = Box(x + 5, y + TILE - 24, 26, 24)
    elif char == "b":
        box = Box(x + 4, y + 8, 28, 20)
    else:
        box = Box(x - 6, y - 6, 48, 48)  # the 48px spike ball, centred on its tile
    kind = {"w": "walker", "b": "bat", "o": "ball_v", "x": "ball_h"}[char]
    return Enemy(kind, box, (box.x, box.y), phase=(col * 0.7 + row * 1.3) % (2 * math.pi))


def _hitbox(enemy: Enemy) -> Box:
    """Smaller than the sprite: forgive near misses (spike balls are round)."""
    b = enemy.box
    inset = 10 if enemy.kind.startswith("ball") else 2
    return Box(b.x + inset, b.y + inset, b.w - 2 * inset, b.h - 2 * inset)


def _approach(value: float, target: float, amount: float) -> float:
    return min(value + amount, target) if value < target else max(value - amount, target)


def _held_only(intent: Intent) -> Intent:
    return Intent(intent.left, intent.right, intent.up, intent.down, False, intent.jump_held)


def load(source: str) -> World:
    return World(TileMap.parse(source))
