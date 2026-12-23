"""Broadside: a top-down sea battle where your cannons only fire out of the sides.
Sail alongside an enemy to hit it, then turn away before it hits back.

Rules live in world.py (pure, tested); this module draws and handles screens and input.
Levels are text maps in levels/ (legend in world.py).
"""

import math
import random
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import pygame

from pigames.config import HEIGHT, WIDTH
from pigames.engine import Game, text
from pigames.engine.assets import Assets
from pigames.engine.pad import Pad, draw_hints
from pigames.engine.progress import Progress
from pigames.engine.tilemap import TileMap
from pigames.games.broadside.world import (
    BALL_SPEED,
    FIRE_ARC,
    FIRE_RANGE,
    PALM,
    ROCK,
    SINK_TIME,
    SPECS,
    TILE,
    Event,
    Fort,
    Intent,
    Island,
    Ship,
    Status,
    World,
    off_beam,
    turn_toward,
)

assets = Assets(__file__)
LEVELS = sorted((Path(__file__).parent / "levels").glob("*.txt"))

ROT_STEPS = 36  # pre-rotated frames per sprite: every 10 degrees
SAIL_COLOUR = {"player": 4, "sloop": 2, "frigate": 3}  # "ship (n)": green, black, red
DAMAGE_STAGES = 4  # intact, damaged, badly damaged, wreck: n, n + 6, n + 12, n + 18
INPUT_DELAY = 0.6  # seconds before an end screen accepts input: a panic press won't skip it
WAKE_EVERY = 0.09
WAKE_LENGTH = 10
LOOK_AHEAD = 70  # the camera leads the ship by this much
POINTER_MARGIN = 12  # off-screen enemy arrows sit this far inside the screen edge

# Tile indices into the built sheet (16 per row, see assets.sheet).
SAND_SET = ((0, 1, 2), (16, 67, 18), (32, 33, 34))  # 3x3: corners, edges, middle
SAND_FILL = (67, 68)
GRASS_SET = ((5, (6, 7), 8), ((21, 37), (22, 38, 39), (24, 40)), (53, (54, 55), 56))
SHALLOW_SET = ((9, 10, 11), (25, 26, 27), (41, 42, 43))  # translucent rim around islands
PALMS, ROCKS = (69, 70, 71), (48, 49, 50, 64, 65, 66)
TOWER, TOWER_RUIN = 12, 13

CHOOSE = Pad(left_right="Level", a="Play")
PLAY = Pad(left_right="Sail", up_down="Sail", a="Fire")
NEXT = Pad(a="Next level", b="Levels")
RETRY = Pad(a="Try again", b="Levels")
DONE = Pad(a="Levels")
SHARP_TURN = 0.9  # radians: beyond this the ship doesn't go at full speed, to turn tighter
BATTLE = 230  # nor with an enemy this close: aiming is hard at full speed

SEA = (171, 227, 245)  # the pack's water tile
SEA_MARK = (200, 239, 251)
FOAM = (250, 254, 255)
INK = (26, 44, 74)  # text: dark fill...
PAPER = (250, 248, 240)  # ...with a light outline
DIM = (110, 130, 150)
HULL = (90, 190, 90)
HULL_LOW = (230, 90, 70)
EMPTY = (190, 205, 215)
RELOAD = (255, 190, 60)


@dataclass
class Effect:
    kind: str
    x: float
    y: float
    age: float = 0.0


# (event, the player's ship) -> sound, where it isn't the event's own name
HEARD = {("fire", False): "distant", ("hit", True): "hurt", ("sink", False): "sunk",
         ("sink", True): "sunk", ("boom", False): "sunk"}  # fmt: skip
SOUNDS = {"fire", "distant", "hit", "hurt", "sunk", "crew", "ground"}
EFFECT_LIFE = {"fire": 0.3, "hit": 0.3, "splash": 0.45, "thud": 0.35, "sink": 0.6,
               "boom": 0.5, "crew": 0.9, "ground": 0.4}  # fmt: skip
MAX_EFFECTS = 60


@dataclass(frozen=True)
class LevelInfo:
    name: str
    about: str
    source: str


def rotations(image: pygame.Surface, art_heading: float) -> list[pygame.Surface]:
    """Frame k shows the art pointing at k * 360 / ROT_STEPS degrees (0 = right, clockwise).
    `art_heading` is where the unrotated art points, in degrees."""
    step = 360 / ROT_STEPS
    return [
        pygame.transform.rotozoom(image, -(k * step - art_heading), 1) for k in range(ROT_STEPS)
    ]


def frame_index(heading: float) -> int:
    return round(math.degrees(heading) / (360 / ROT_STEPS)) % ROT_STEPS


def damage_stage(ship: Ship) -> int:
    if not ship.afloat:
        return 3
    left = ship.hull / ship.spec.hull
    return 0 if left > 0.66 else 1 if left > 0.33 else 2


def island_tile(island: Island, col: int, row: int) -> int:
    """The tile for (col, row) inside `island`: corners, edges or middle of its art set."""
    ix = 0 if col == island.col else 2 if col == island.col + island.w - 1 else 1
    iy = 0 if row == island.row else 2 if row == island.row + island.h - 1 else 1
    choice = (col * 7 + row * 13) % 6  # varied but always the same per tile
    if not island.grassy:
        tile = SAND_SET[iy][ix]
        return SAND_FILL[choice % 2] if (ix, iy) == (1, 1) else tile
    pick = GRASS_SET[iy][ix]
    if isinstance(pick, int):
        return pick
    if (ix, iy) == (1, 1):  # mostly plain grass, the odd flowery patch
        return pick[0] if choice < 4 else pick[choice % 2 + 1]
    return pick[(col + row) % 2]


class Broadside(Game):
    title = "Pirate Battle"
    controls = {"left": "a", "right": "d", "up": "w", "down": "s", "fire": "j",
                "back": "k"}  # fmt: skip
    buzzes = {
        "hit": (25,),
        "hurt": (110,),
        "ground": (70,),
        "sunk": (60, 40, 90),
        "crew": (25, 40, 25),
        "failed": (180, 80, 250),
        "cleared": (40, 60, 40, 60, 80),
    }

    def setup(self) -> None:
        self.font = assets.path("LilitaOne.ttf")
        self.tiles = assets.sheet("tiles", TILE)
        # Ship art points its bow down (90 degrees).
        self.ship_frames = {
            kind: [
                rotations(assets.image(f"ship ({colour + 6 * stage})"), 90)
                for stage in range(DAMAGE_STAGES)
            ]
            for kind, colour in SAIL_COLOUR.items()
        }
        self.dinghy_frames = rotations(assets.image("dinghyLarge1"), 90)
        self.cannon_frames = rotations(assets.image("cannon"), 0)  # muzzle points right
        self.ruin = self.tiles[TOWER_RUIN].copy()
        self.ruin.fill((110, 100, 100, 255), special_flags=pygame.BLEND_RGBA_MULT)
        self.ball = assets.image("cannonBall")
        self.crew = assets.image("crew (1)")
        self.wood = [assets.image(f"wood ({i})") for i in (1, 2, 3, 4)]
        self.explosions = [assets.image(f"explosion{i}") for i in (1, 2, 3)]
        self.flames = [assets.image(f"fire{i}") for i in (1, 2)]
        self.levels = [_level_info(path.read_text()) for path in LEVELS]
        self.progress = Progress(self.storage, levels=len(self.levels), lower_is_better={"time"})
        self.menu_background = self._build_sea(World(TileMap.parse(self.levels[0].source)))
        self.selected = self.progress.unlocked - 1
        self.state = "select"  # select -> playing -> cleared / failed -> ...
        self.clock = 0.0
        self.ended_at = 0.0
        self.records: set[str] = set()
        self.effects: list[Effect] = []
        self.wakes: dict[int, deque[tuple[float, float]]] = {}
        self.wake_timer = 0.0

    def pad(self) -> Pad:
        if self.state == "select":
            return CHOOSE
        if self.state == "playing":
            return PLAY
        if self.state == "failed":
            return RETRY
        return DONE if self.selected == len(self.levels) - 1 else NEXT

    # --- screens & input ----------------------------------------------------

    def update(self, dt: float) -> None:
        self.clock += dt
        if self.state == "select":
            self._update_select()
        elif self.state == "playing":
            self._update_playing(dt)
        else:
            self._update_world(dt, Intent())  # let the sea settle behind the panel
            if self.clock - self.ended_at > INPUT_DELAY:
                if self.input.pressed("fire"):
                    last = self.selected == len(self.levels) - 1
                    if self.state == "cleared" and last:
                        self.state = "select"
                    else:
                        if self.state == "cleared":
                            self.selected += 1
                        self._start(self.selected)
                elif self.input.pressed("back"):
                    self.state = "select"

    def _update_select(self) -> None:
        step = self.input.pressed("right") - self.input.pressed("left")
        before = self.selected
        self.selected = max(0, min(self.progress.unlocked - 1, self.selected + step))
        if self.selected != before:
            self.effect("select")
        if self.input.pressed("fire"):
            self.effect("start")
            self._start(self.selected)

    def _update_playing(self, dt: float) -> None:
        reloading = self.world.player.reload > 0
        self._update_world(dt, self._orders())
        w = self.world
        if reloading and w.player.reload <= 0 and w.player.afloat:
            self.effect("loaded")
        if w.status is Status.CLEARED:
            self.records = self.progress.finish(
                self.selected, time=round(w.time, 1), hull=w.player.hull
            )
            self.state, self.ended_at = "cleared", self.clock
            self.effect("cleared")
        elif w.status is Status.FAILED:
            self.state, self.ended_at = "failed", self.clock
            self.effect("failed")

    def _orders(self) -> Intent:
        """The ship sails where the stick points. Let go, and it slows down."""
        held, player = self.input.held, self.world.player
        dx, dy = held("right") - held("left"), held("down") - held("up")
        fire = self.input.pressed("fire")
        if not (dx or dy):
            return Intent(sail=-player.sail, fire=fire)
        course = math.atan2(dy, dx)
        straight = abs(turn_toward(player.heading, course)) < SHARP_TURN
        targets: list[Ship | Fort] = [ship for ship in self.world.enemies if ship.afloat]
        targets += [fort for fort in self.world.forts if fort.standing]
        near = any(math.hypot(t.x - player.x, t.y - player.y) < BATTLE for t in targets)
        sail = 2 if straight and not near else 1
        return Intent(toward=course, sail=sail - player.sail, fire=fire)

    def _sounds(self) -> None:
        """One of each kind at most: the balls of a volley land together."""
        names = set()
        for event in self.world.events:
            x, y = event.x - self.cam_x, event.y - self.cam_y
            if not (-80 < x < WIDTH + 80 and -80 < y < HEIGHT + 80):
                continue  # too far away to hear
            if event.kind == "ground" and not event.mine:
                continue
            names.add(HEARD.get((event.kind, event.mine), event.kind))
        for name in sorted(names & SOUNDS):
            self.effect(name)

    def _update_world(self, dt: float, intent: Intent) -> None:
        self.world.step(dt, intent)
        for event in self.world.events:
            self._add_effect(event)
        self._sounds()
        for effect in self.effects:
            effect.age += dt
        if any(e.age > EFFECT_LIFE[e.kind] for e in self.effects):
            self.effects = [e for e in self.effects if e.age <= EFFECT_LIFE[e.kind]]
        self._update_wakes(dt)
        self._follow_camera(dt)

    def _add_effect(self, event: Event) -> None:
        if len(self.effects) < MAX_EFFECTS:
            self.effects.append(Effect(event.kind, event.x, event.y))

    def _update_wakes(self, dt: float) -> None:
        """A trail of foam behind each moving ship, sampled every WAKE_EVERY seconds."""
        self.wake_timer += dt
        if self.wake_timer < WAKE_EVERY:
            return
        self.wake_timer = 0.0
        w = self.world
        for ship in (w.player, *w.enemies):
            trail = self.wakes.setdefault(id(ship), deque(maxlen=WAKE_LENGTH))
            if ship.afloat and ship.speed > 8:
                back = ship.spec.spacing + ship.spec.radius
                trail.append((ship.x - math.cos(ship.heading) * back,
                              ship.y - math.sin(ship.heading) * back))  # fmt: skip
            elif trail:
                trail.popleft()

    def _start(self, index: int) -> None:
        """Build a level and everything drawn from it (once, not per frame)."""
        self.world = World(TileMap.parse(self.levels[index].source))
        self.sea = self._build_sea(self.world)
        self.effects, self.wakes = [], {}
        self.cam_x, self.cam_y = self._camera_target()
        self.state = "playing"

    def _build_sea(self, world: World) -> pygame.Surface:
        """The whole level's water, islands and rocks, drawn once."""
        level = world.level
        surface = pygame.Surface((max(world.width, WIDTH), max(world.height, HEIGHT))).convert()
        surface.fill(SEA)
        rng = random.Random(level.width * 31 + level.height)  # the same waves every time
        for _ in range(world.width * world.height // 2500):
            x, y = rng.randrange(world.width), rng.randrange(world.height)
            length = rng.randint(6, 14)
            pygame.draw.line(surface, SEA_MARK, (x, y), (x + length, y), 2)
        tiles = self.tiles
        for island in world.islands:  # shallows first: they reach one tile past the shore
            for row in range(island.row - 1, island.row + island.h + 1):
                iy = 0 if row == island.row - 1 else 2 if row == island.row + island.h else 1
                for col in range(island.col - 1, island.col + island.w + 1):
                    ix = 0 if col == island.col - 1 else 2 if col == island.col + island.w else 1
                    surface.blit(tiles[SHALLOW_SET[iy][ix]], (col * TILE, row * TILE))
        for island in world.islands:
            for row in range(island.row, island.row + island.h):
                for col in range(island.col, island.col + island.w):
                    surface.blit(tiles[island_tile(island, col, row)], (col * TILE, row * TILE))
        for col, row, _ in level.find(PALM):
            surface.blit(tiles[PALMS[(col + row) % len(PALMS)]], (col * TILE, row * TILE))
        for col, row, _ in level.find(ROCK):
            surface.blit(tiles[ROCKS[(col * 3 + row) % len(ROCKS)]], (col * TILE, row * TILE))
        return surface

    def _camera_target(self) -> tuple[float, float]:
        p, w = self.world.player, self.world
        x = p.x + math.cos(p.heading) * LOOK_AHEAD - WIDTH / 2
        y = p.y + math.sin(p.heading) * LOOK_AHEAD - HEIGHT / 2
        x = min(max(x, 0), max(0, w.width - WIDTH))
        y = min(max(y, 0), max(0, w.height - HEIGHT))
        return x, y

    def _follow_camera(self, dt: float) -> None:
        tx, ty = self._camera_target()
        ease = min(1.0, dt * 3)
        self.cam_x += (tx - self.cam_x) * ease
        self.cam_y += (ty - self.cam_y) * ease

    # --- drawing ------------------------------------------------------------

    def draw(self, screen: pygame.Surface) -> None:
        if self.state == "select":
            self._draw_select(screen)
            return
        cx, cy = round(self.cam_x), round(self.cam_y)
        screen.blit(self.sea, (0, 0), (cx, cy, WIDTH, HEIGHT))
        self._draw_things(screen, cx, cy)
        self._draw_pointers(screen, cx, cy)
        self._draw_hud(screen)
        if self.state == "cleared":
            self._draw_cleared(screen)
        elif self.state == "failed":
            self._draw_failed(screen)

    def _draw_things(self, screen: pygame.Surface, cx: int, cy: int) -> None:
        w = self.world
        bob = round(2 * math.sin(self.clock * 3))
        for crew in w.crew:
            if not crew.taken:
                pos = (round(crew.x) - cx, round(crew.y) - cy + bob)
                screen.blit(self.crew, self.crew.get_rect(center=pos))
        for trail in self.wakes.values():
            for i, (x, y) in enumerate(trail):
                radius = 1 + i * 3 // WAKE_LENGTH
                pygame.draw.circle(screen, FOAM, (round(x) - cx, round(y) - cy), radius)
        ships = sorted((w.player, *w.enemies), key=lambda s: s.afloat)  # wrecks underneath
        self._draw_aim(screen, cx, cy)
        for ship in ships:
            self._draw_ship(screen, ship, cx, cy)
        for fort in w.forts:
            self._draw_fort(screen, fort, cx, cy)
        for ball in w.balls:
            screen.blit(self.ball, (round(ball.x) - cx - 3, round(ball.y) - cy - 3))
        for effect in self.effects:
            self._draw_effect(screen, effect, cx, cy)

    def _draw_aim(self, screen: pygame.Surface, cx: int, cy: int) -> None:
        """Loaded guns: dots where the balls would fly, gold when an enemy is in the way."""
        w, p = self.world, self.world.player
        if not p.afloat or p.reload > 0 or self.state != "playing":
            return
        good = any(
            ship.afloat
            and math.hypot(ship.x - p.x, ship.y - p.y) < FIRE_RANGE
            and off_beam(p, ship) < FIRE_ARC
            for ship in w.enemies
        )
        ahead_x, ahead_y = math.cos(p.heading), math.sin(p.heading)
        for side in (-1, 1):
            vx = -ahead_y * side * BALL_SPEED + ahead_x * p.speed
            vy = ahead_x * side * BALL_SPEED + ahead_y * p.speed
            for i in range(2, 8):
                t = i * 0.085
                dot = (round(p.x + vx * t) - cx, round(p.y + vy * t) - cy)
                pygame.draw.circle(screen, RELOAD if good else FOAM, dot, 3 if good else 2)

    def _draw_ship(self, screen: pygame.Surface, ship: Ship, cx: int, cy: int) -> None:
        if ship.kind == "dinghy":
            if not ship.afloat:
                return  # blown to bits: the explosion effect covers it
            image = self.dinghy_frames[frame_index(ship.heading)]
        else:
            image = self.ship_frames[ship.kind][damage_stage(ship)][frame_index(ship.heading)]
        pos = (round(ship.x) - cx, round(ship.y) - cy)
        if not -60 < pos[0] < WIDTH + 60 or not -60 < pos[1] < HEIGHT + 60:
            return
        if ship.afloat:
            screen.blit(image, image.get_rect(center=pos))
        else:  # the wreck slowly goes under (frames are shared: restore their alpha)
            image.set_alpha(round(255 * max(0.0, 1 - ship.sunk_for / SINK_TIME)))
            screen.blit(image, image.get_rect(center=pos))
            image.set_alpha(255)
        if ship.afloat and damage_stage(ship) == 2:
            flame = self.flames[int(self.clock * 8 + ship.x) % 2]
            screen.blit(flame, flame.get_rect(midbottom=(pos[0] + 4, pos[1] + 4)))

    def _draw_fort(self, screen: pygame.Surface, fort: Fort, cx: int, cy: int) -> None:
        pos = (round(fort.x) - cx, round(fort.y) - cy)
        if fort.standing:
            tower = self.tiles[TOWER]
            screen.blit(tower, tower.get_rect(center=pos))
            cannon = self.cannon_frames[frame_index(fort.aim)]
            screen.blit(cannon, cannon.get_rect(center=pos))
            if fort.hull <= 2:
                flame = self.flames[int(self.clock * 8) % 2]
                screen.blit(flame, flame.get_rect(midbottom=(pos[0] - 6, pos[1] + 2)))
        else:
            screen.blit(self.ruin, self.ruin.get_rect(center=pos))

    def _draw_effect(self, screen: pygame.Surface, effect: Effect, cx: int, cy: int) -> None:
        x, y = round(effect.x) - cx, round(effect.y) - cy
        t = effect.age / EFFECT_LIFE[effect.kind]  # 0 -> 1 over the effect's life
        kind = effect.kind
        if kind == "fire":
            pygame.draw.circle(screen, FOAM, (x, y), 3 + round(7 * t), 2)
        elif kind in ("splash", "thud", "ground"):
            colour = FOAM if kind == "splash" else (190, 160, 110)
            pygame.draw.circle(screen, colour, (x, y), 2 + round(9 * t), 2)
        elif kind == "hit":
            boom = self.explosions[2]
            screen.blit(boom, boom.get_rect(center=(x, y)))
            for i, piece in enumerate(self.wood[:3]):
                angle = i * 2.1 + effect.x
                d = 6 + 20 * t
                screen.blit(piece, (x + round(math.cos(angle) * d), y + round(math.sin(angle) * d)))
        elif kind in ("sink", "boom"):
            boom = self.explosions[min(2, int(t * 3))]
            screen.blit(boom, boom.get_rect(center=(x, y)))
        elif kind == "crew":
            self._label(screen, "+repair", (x, y - 20 - round(24 * t)), 16)

    def _draw_pointers(self, screen: pygame.Surface, cx: int, cy: int) -> None:
        """An arrow on the screen edge toward each enemy out of view."""
        w = self.world
        targets = [(s.x, s.y) for s in w.enemies if s.afloat]
        targets += [(f.x, f.y) for f in w.forts if f.standing]
        mid_x, mid_y = WIDTH / 2, HEIGHT / 2
        for x, y in targets:
            dx, dy = x - cx - mid_x, y - cy - mid_y
            if abs(dx) < mid_x + 16 and abs(dy) < mid_y + 16:
                continue  # on screen (or nearly)
            # Scale the direction to just inside the screen edge (below the HUD at the top).
            scale = min((mid_x - POINTER_MARGIN) / abs(dx) if dx else math.inf,
                        (mid_y - POINTER_MARGIN) / abs(dy) if dy else math.inf)  # fmt: skip
            px, py = mid_x + dx * scale, max(56.0, mid_y + dy * scale)
            angle = math.atan2(dy, dx)
            tip = (px + math.cos(angle) * 8, py + math.sin(angle) * 8)
            left = (px + math.cos(angle + 2.5) * 7, py + math.sin(angle + 2.5) * 7)
            right = (px + math.cos(angle - 2.5) * 7, py + math.sin(angle - 2.5) * 7)
            pygame.draw.polygon(screen, HULL_LOW, (tip, left, right))
            pygame.draw.polygon(screen, INK, (tip, left, right), 1)

    def _draw_hud(self, screen: pygame.Surface) -> None:
        w = self.world
        p = w.player
        spec = SPECS["player"]
        low = p.hull <= spec.hull // 3
        for i in range(spec.hull):
            colour = (HULL_LOW if low else HULL) if i < p.hull else EMPTY
            pygame.draw.rect(screen, colour, (8 + i * 13, 8, 10, 14), border_radius=3)
            pygame.draw.rect(screen, INK, (8 + i * 13, 8, 10, 14), 1, border_radius=3)
        ready = 1 - p.reload / spec.reload
        bar = pygame.Rect(8, 26, spec.hull * 13 - 3, 6)
        pygame.draw.rect(screen, EMPTY, bar, border_radius=3)
        pygame.draw.rect(screen, RELOAD if ready < 1 else INK,
                         (bar.x, bar.y, round(bar.w * ready), bar.h), border_radius=3)  # fmt: skip
        self._label(screen, f"Enemies {w.enemies_left}", (WIDTH // 2, 6), 24)
        self._label(screen, _clock(w.time), (WIDTH - 10, 6), 24, anchor="topright")

    def _draw_select(self, screen: pygame.Surface) -> None:
        screen.blit(self.menu_background, (0, 0))
        self._label(screen, self.title, (WIDTH // 2, 14), 48)
        self._label(
            screen, "Your cannons fire from the sides. Sink them all.", (WIDTH // 2, 72), 16
        )
        card_w, gap = 70, 6
        left = (WIDTH - len(self.levels) * (card_w + gap) + gap) // 2
        for i in range(len(self.levels)):
            rect = pygame.Rect(left + i * (card_w + gap), 110, card_w, 104)
            unlocked = self.progress.is_unlocked(i)
            pygame.draw.rect(screen, PAPER if unlocked else (200, 205, 210), rect, border_radius=6)
            if i == self.selected:
                pygame.draw.rect(screen, INK, rect.inflate(6, 6), width=3, border_radius=8)
            colour = INK if unlocked else DIM
            self._label(screen, str(i + 1), (rect.centerx, rect.y + 6), 32, color=colour)
            if not unlocked:
                self._label(screen, "locked", (rect.centerx, rect.y + 62), 16, color=DIM)
                continue
            best = self.progress.best(i)
            if best:
                self._label(screen, _clock(best["time"]), (rect.centerx, rect.y + 52), 16)
                self._label(screen, f"hull {int(best.get('hull', 0))}", (rect.centerx, rect.y + 72),
                            16)  # fmt: skip
        info = self.levels[self.selected]
        self._label(screen, info.name, (WIDTH // 2, 230), 32)
        self._label(screen, info.about, (WIDTH // 2, 270), 16)
        self._label(screen, "Point the stick where you want to sail. Let go to slow down.",
                    (WIDTH // 2, 294), 16)  # fmt: skip
        self._hints(screen, (WIDTH // 2, 336))

    def _hints(self, screen: pygame.Surface, center: tuple[int, int]) -> None:
        draw_hints(screen, self.pad(), center, font=self.font, color=INK, outline=PAPER)

    def _panel(self, screen: pygame.Surface, w: int, h: int) -> pygame.Rect:
        panel = pygame.Rect(0, 0, w, h)
        panel.center = (WIDTH // 2, HEIGHT // 2 + 10)
        pygame.draw.rect(screen, PAPER, panel, border_radius=8)
        pygame.draw.rect(screen, INK, panel, width=3, border_radius=8)
        return panel

    def _draw_cleared(self, screen: pygame.Surface) -> None:
        w = self.world
        panel = self._panel(screen, 340, 170)
        cx = panel.centerx
        self._label(screen, "Victory!", (cx, panel.y + 12), 32)
        rows = [("time", f"Time  {_clock(w.time)}"),
                ("hull", f"Hull  {w.player.hull} / {w.player.spec.hull}")]  # fmt: skip
        for i, (name, line) in enumerate(rows):
            record = "  best!" if name in self.records else ""
            self._label(screen, line + record, (cx, panel.y + 60 + i * 30), 24)
        if self.clock - self.ended_at > INPUT_DELAY:
            self._hints(screen, (cx, panel.bottom - 22))

    def _draw_failed(self, screen: pygame.Surface) -> None:
        panel = self._panel(screen, 300, 120)
        self._label(screen, "Sunk!", (panel.centerx, panel.y + 14), 32)
        if self.clock - self.ended_at > INPUT_DELAY:
            self._hints(screen, (panel.centerx, panel.bottom - 26))

    def _label(
        self,
        screen: pygame.Surface,
        message: str,
        pos: tuple[int, int],
        size: int,
        *,
        color: tuple[int, int, int] = INK,
        anchor: text.Anchor = "midtop",
    ) -> None:
        """Dark text with a light border: reads on the pale sea and on the islands."""
        text.draw(screen, message, pos, size=size, color=color, anchor=anchor, font=self.font,
                  outline=PAPER, smooth=True)  # fmt: skip


def _level_info(source: str) -> LevelInfo:
    header = TileMap.parse(source).header
    return LevelInfo(header.get("name", "?"), header.get("about", ""), source)


def _clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


GAME = Broadside
