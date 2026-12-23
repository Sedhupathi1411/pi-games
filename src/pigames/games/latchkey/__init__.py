"""Latchkey: a platformer where the exit is locked. Find the key and carry it to the door;
get hit and you drop it, and it floats back to where you found it.

Rules live in world.py (pure, tested); this module draws and handles screens and input.
Levels are text maps in levels/ (legend in world.py).
"""

import math
from dataclasses import dataclass
from pathlib import Path

import pygame

from pigames.config import HEIGHT, WIDTH
from pigames.engine import Game, Pad, text
from pigames.engine.assets import Assets
from pigames.engine.pad import draw_hints
from pigames.engine.progress import Progress
from pigames.engine.tilemap import TileMap
from pigames.games.latchkey.world import (
    LADDER,
    ONE_WAY,
    SOLID,
    SPIKES,
    TILE,
    WATER,
    Enemy,
    Intent,
    Status,
    World,
)

assets = Assets(__file__)
LEVELS = sorted((Path(__file__).parent / "levels").glob("*.txt"))

# Sprite indices into the built sheets (the sheet is read row by row, see assets.sheet).
ALIENS = {"Green": (0, 1), "Blue": (2, 3), "Pink": (4, 5), "Yellow": (6, 7), "Beige": (9, 10)}
WALKER, WALKER_FLAT, BAT, SPIKE_BALL = (18, 19), 20, (24, 25, 26, 25), 8
KEY, HEART, HEART_EMPTY, GEM, COIN = 27, 44, 46, 67, (151, 152)
SPRING_UP, SPRING_DOWN, FLAG, POLE, DOOR_TOP, DOOR = 108, 107, (111, 112), 131, 130, 150
LADDER_TOP, LADDER_MID, SPIKE_TILE = 51, 71, 68
WATER_TOP, WATER_DEEP = (33, 53), 73
FILL_VARIANTS = (122, 4, 5, 24, 25, 104)  # plain dirt, mixed so big areas don't look tiled


@dataclass(frozen=True)
class Theme:
    surface: tuple[int, int]  # ground tiles: 1-tile-thick strip, top of a thicker block
    platform: tuple[int, int, int, int]  # one-way platform: left, middle, right, single
    decor: dict[str, int]  # map char -> tile
    background: tuple[int, int, int, int]  # sky, horizon a, horizon b, below (48px tiles)


THEMES = {
    "grass": Theme((0, 20), (48, 49, 50, 49), {"g": 124, "t": 126},
                   (0, 8, 9, 16)),
    "sand": Theme((40, 60), (48, 49, 50, 49), {"g": 124, "t": 127},
                  (4, 12, 13, 20)),
    "snow": Theme((80, 100), (153, 154, 155, 156), {"g": 144, "t": 126},
                  (2, 10, 11, 18)),
}  # fmt: skip
DECOR = {"m": 128, "n": 145, "r": 106, "<": 87, ">": 88, "i": 85}  # any theme
HORIZON_Y = 200
PARALLAX = 0.3
INPUT_DELAY = 0.6  # seconds before an end screen accepts input: a panic press won't skip it

CHOOSE = Pad(left_right="Level", up_down="Alien", a="Play")
PLAY = Pad(left_right="Run", up_down="Climb", a="Jump")
NEXT = Pad(a="Next level", b="Levels")
RETRY = Pad(a="Try again", b="Levels")
DONE = Pad(a="Levels")

INK = (40, 30, 50)
PAPER = (250, 248, 240)
DIM = (120, 110, 130)


def ground_tile(level: TileMap, col: int, row: int, theme: Theme) -> int:
    """Pick the ground tile from its neighbours: borders only where ground meets air.

    The map's left, right and bottom edges count as ground, so no border is drawn there.
    """

    def ground(c: int, r: int) -> bool:
        outside = c < 0 or c >= level.width or r >= level.height
        return outside or level.at(c, r) == SOLID

    left, right = ground(col - 1, row), ground(col + 1, row)
    up, down = ground(col, row - 1), ground(col, row + 1)
    # Each tile row of the sheet goes: open both sides, open left, closed, open right.
    side = 0 if not (left or right) else 1 if not left else 3 if not right else 2
    # Rows: a 1-tile-thick strip, the top of a block, its inside, its bottom.
    base = {
        (False, False): theme.surface[0],
        (False, True): theme.surface[1],
        (True, True): 120,
        (True, False): 140,
    }[(up, down)]
    if base == 120 and side == 2:
        return FILL_VARIANTS[(col * 7 + row * 13) % len(FILL_VARIANTS)]
    return base + side


def static_tile(level: TileMap, col: int, row: int, theme: Theme) -> int | None:
    """The tile that never changes at (col, row), or None (empty or drawn elsewhere)."""
    char, above = level.at(col, row), level.at(col, row - 1)
    if char == SOLID:
        return ground_tile(level, col, row, theme)
    if char == ONE_WAY:
        left, right = level.at(col - 1, row) == ONE_WAY, level.at(col + 1, row) == ONE_WAY
        return theme.platform[1 if left and right else 0 if right else 2 if left else 3]
    fixed = {
        LADDER: LADDER_MID if above == LADDER else LADDER_TOP,
        WATER: WATER_DEEP if above == WATER else None,  # the wavy top is animated
        SPIKES: SPIKE_TILE,
        "D": DOOR,
    }
    if char in fixed:
        return fixed[char]
    if level.at(col, row + 1) == "D":
        return DOOR_TOP
    return theme.decor.get(char, DECOR.get(char))


@dataclass(frozen=True)
class LevelInfo:
    name: str
    about: str  # one line on what the level is about, from its `about = ...` header
    source: str


class Latchkey(Game):
    title = "Key Quest"
    controls = {"left": "a", "right": "d", "up": "w", "down": "s", "jump": "j", "back": "k"}
    buzzes = {
        "spring": (30,),
        "stomp": (40,),
        "checkpoint": (30,),
        "key": (30, 50, 30),
        "gem": (25,),
        "hurt": (120,),
        "failed": (300,),
        "cleared": (40, 60, 40, 60, 150),
    }

    def setup(self) -> None:
        self.font = assets.path("PixelifySans.ttf")
        self.tiles = assets.sheet("tiles", TILE)
        chars = assets.sheet("characters", 48)
        # Sprites face right; mirrored copies are made once here, keyed by facing.
        self.chars = {1: chars, -1: [pygame.transform.flip(frame, True, False) for frame in chars]}
        self.spike_ball = [pygame.transform.rotate(chars[SPIKE_BALL], -a) for a in range(0, 90, 15)]
        self.flag_idle = self.tiles[FLAG[0]].copy()
        self.flag_idle.fill((150, 150, 150, 255), special_flags=pygame.BLEND_RGBA_MULT)
        self.gem_empty = self.tiles[GEM].copy()
        self.gem_empty.fill((70, 70, 80, 140), special_flags=pygame.BLEND_RGBA_MULT)
        self.backgrounds = assets.sheet("backgrounds", 48)
        self.menu_background = self._build_background(THEMES["grass"])
        self.levels = [_level_info(path.read_text()) for path in LEVELS]
        self.progress = Progress(self.storage, levels=len(self.levels), lower_is_better={"time"})
        self.alien = self.storage.get("alien", "Green")
        if self.alien not in ALIENS:
            self.alien = "Green"
        self.selected = self.progress.unlocked - 1
        self.state = "select"  # select -> playing -> cleared / failed -> ...
        self.clock = 0.0
        self.ended_at = 0.0
        self.records: set[str] = set()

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
        elif self.clock - self.ended_at > INPUT_DELAY:
            if self.input.pressed("jump"):
                last = self.selected == len(self.levels) - 1
                if self.state == "cleared" and not last:
                    self.selected += 1
                if self.state == "cleared" and last:
                    self.state = "select"
                else:
                    self._start(self.selected)
            elif self.input.pressed("back"):
                self.state = "select"

    def _update_select(self) -> None:
        step = self.input.pressed("right") - self.input.pressed("left")
        before = self.selected, self.alien
        self.selected = max(0, min(self.progress.unlocked - 1, self.selected + step))
        turn = self.input.pressed("down") - self.input.pressed("up")
        if turn:
            names = list(ALIENS)
            self.alien = names[(names.index(self.alien) + turn) % len(names)]
            self.storage.set("alien", self.alien)
        if (self.selected, self.alien) != before:
            self.effect("select")
        if self.input.pressed("jump"):
            self.effect("start")
            self._start(self.selected)

    def _update_playing(self, dt: float) -> None:
        held = self.input.held
        intent = Intent(
            left=held("left"), right=held("right"), up=held("up"), down=held("down"),
            jump=self.input.pressed("jump"), jump_held=held("jump"),
        )  # fmt: skip
        self.world.step(dt, intent)
        for event in self.world.events:
            self.effect(event)
        self._follow_camera(dt)
        if self.world.status is Status.CLEARED:
            w = self.world
            self.records = self.progress.finish(
                self.selected, time=round(w.time, 1), coins=w.coins, gems=w.gems
            )
            self.state, self.ended_at = "cleared", self.clock
        elif self.world.status is Status.FAILED:
            self.state, self.ended_at = "failed", self.clock

    def _start(self, index: int) -> None:
        """Build a level and everything drawn from it (once, not per frame)."""
        info = self.levels[index]
        self.world = World(TileMap.parse(info.source))
        level = self.world.level
        self.theme = THEMES[level.header.get("theme", "grass")]
        self.cells = [
            [self._tile(static_tile(level, col, row, self.theme)) for col in range(level.width)]
            for row in range(level.height)
        ]
        self.water_tops = [
            (col, row) for col, row, _ in level.find(WATER) if level.at(col, row - 1) != WATER
        ]
        self.background = self._build_background(self.theme)
        self.level_size = (level.width * TILE, level.height * TILE)
        self.cam_x, self.cam_y = self._camera_target()
        self.state = "playing"

    def _tile(self, index: int | None) -> pygame.Surface | None:
        return None if index is None else self.tiles[index]

    def _build_background(self, theme: Theme) -> pygame.Surface:
        """Sky, a horizon strip and the ground below it, two tiles wider than the screen
        so it can scroll by whole pattern widths."""
        sky, horizon_a, horizon_b, below = (self.backgrounds[i] for i in theme.background)
        surface = pygame.Surface((WIDTH + 96, HEIGHT)).convert()
        for x in range(0, surface.get_width(), 48):
            for y in range(HORIZON_Y - 48, -48, -48):
                surface.blit(sky, (x, y))
            surface.blit(horizon_a if x // 48 % 2 == 0 else horizon_b, (x, HORIZON_Y))
            for y in range(HORIZON_Y + 48, HEIGHT, 48):
                surface.blit(below, (x, y))
        return surface

    def _camera_target(self) -> tuple[float, float]:
        p = self.world.player
        x, y = p.box.center
        level_w, level_h = self.level_size
        x = min(max(x + p.facing * 40 - WIDTH / 2, 0), level_w - WIDTH)
        y = min(max(y - HEIGHT * 0.55, 0), level_h - HEIGHT)
        return x, y

    def _follow_camera(self, dt: float) -> None:
        tx, ty = self._camera_target()
        ease = min(1.0, dt * 6)
        self.cam_x += (tx - self.cam_x) * ease
        self.cam_y += (ty - self.cam_y) * min(1.0, dt * 8)

    # --- drawing ------------------------------------------------------------

    def draw(self, screen: pygame.Surface) -> None:
        if self.state == "select":
            self._draw_select(screen)
            return
        self._draw_level(screen)
        self._draw_hud(screen)
        if self.state == "cleared":
            self._draw_cleared(screen)
        elif self.state == "failed":
            self._draw_failed(screen)

    def _draw_level(self, screen: pygame.Surface) -> None:
        cx, cy = round(self.cam_x), round(self.cam_y)
        screen.blit(self.background, (-(int(cx * PARALLAX) % 96), 0))
        first_col, first_row = max(0, cx // TILE), max(0, cy // TILE)
        last_col = min(len(self.cells[0]), (cx + WIDTH) // TILE + 1)
        last_row = min(len(self.cells), (cy + HEIGHT) // TILE + 1)
        for row in range(first_row, last_row):
            cells, y = self.cells[row], row * TILE - cy
            for col in range(first_col, last_col):
                tile = cells[col]
                if tile is not None:
                    screen.blit(tile, (col * TILE - cx, y))
        wave = self.tiles[WATER_TOP[int(self.clock * 2.5) % 2]]
        for col, row in self.water_tops:
            if first_col <= col < last_col:
                screen.blit(wave, (col * TILE - cx, row * TILE - cy))
        self._draw_things(screen, cx, cy)

    def _draw_things(self, screen: pygame.Surface, cx: int, cy: int) -> None:
        w, tiles, clock = self.world, self.tiles, self.clock
        bob = round(3 * math.sin(clock * 4))
        for flag in w.flags:
            x, y = flag.col * TILE - cx, flag.row * TILE - cy
            screen.blit(tiles[POLE], (x, y))
            cloth = tiles[FLAG[int(clock * 6) % 2]] if flag.active else self.flag_idle
            screen.blit(cloth, (x, y - TILE))
        for spring in w.springs:
            frame = SPRING_DOWN if spring.pressed else SPRING_UP
            screen.blit(tiles[frame], (spring.col * TILE - cx, spring.row * TILE - cy))
        for pickup in w.pickups:
            if pickup.taken:
                continue
            if pickup.kind == "coin":
                image, dy = tiles[COIN[int(clock * 5 + pickup.col) % 2]], 0
            else:
                image, dy = tiles[GEM if pickup.kind == "gem" else HEART], bob
            screen.blit(image, (pickup.col * TILE - cx, pickup.row * TILE - cy + dy))
        for enemy in w.enemies:
            if enemy.alive:
                self._draw_enemy(screen, enemy, cx, cy)
        key_bob = bob if w.key.at_home else 0
        key_pos = (round(w.key.x) - cx, round(w.key.y) - cy + key_bob)
        if not w.key.carried:
            screen.blit(tiles[KEY], key_pos)
        self._draw_player(screen, cx, cy)
        if w.key.carried:
            screen.blit(tiles[KEY], key_pos)
        if not w.key.carried and w.player.box.overlaps(w.door):
            door_x = round(w.door.center[0]) - cx
            self._label(screen, "Locked! Find the key", (door_x, round(w.door.y) - cy - 56), 16)

    def _draw_enemy(self, screen: pygame.Surface, enemy: Enemy, cx: int, cy: int) -> None:
        box, frames = enemy.box, self.chars[1 if enemy.direction > 0 else -1]
        if enemy.kind == "walker":
            index = WALKER_FLAT if enemy.squashed else WALKER[int(self.clock * 6) % 2]
        elif enemy.kind == "bat":
            index = BAT[2] if enemy.squashed else BAT[int(self.clock * 10) % len(BAT)]
        else:
            ball = self.spike_ball[int(self.clock * 12) % len(self.spike_ball)]
            screen.blit(ball, ball.get_rect(center=(round(box.center[0]) - cx,
                                                   round(box.center[1]) - cy)))  # fmt: skip
            return
        image = frames[index]
        screen.blit(image, image.get_rect(midbottom=(round(box.center[0]) - cx,
                                                     round(box.bottom) - cy)))  # fmt: skip

    def _draw_player(self, screen: pygame.Surface, cx: int, cy: int) -> None:
        p = self.world.player
        if p.invulnerable and int(self.clock * 14) % 2:
            return  # blink while invulnerable
        stand, walk = ALIENS[self.alien]
        if p.climbing:
            index = walk if int(p.box.y / 12) % 2 else stand
        elif not p.on_ground:
            index = walk
        elif abs(p.vx) > 20:
            index = walk if int(self.clock * 8) % 2 else stand
        else:
            index = stand
        image = self.chars[p.facing][index]
        pos = (round(p.box.center[0]) - cx, round(p.box.bottom) - cy + 1)
        screen.blit(image, image.get_rect(midbottom=pos))

    def _draw_hud(self, screen: pygame.Surface) -> None:
        w, tiles = self.world, self.tiles
        for i in range(3):
            screen.blit(tiles[HEART if i < w.hearts else HEART_EMPTY], (4 + i * 30, 2))
        screen.blit(tiles[COIN[0]], (100, 2))
        self._label(screen, str(w.coins), (134, 8), 24, anchor="topleft")
        for i in range(w.total_gems):
            gem = tiles[GEM] if i < w.gems else self.gem_empty
            screen.blit(gem, (180 + i * 30, 2))
        if w.key.carried:
            screen.blit(tiles[KEY], (280, 2))
        seconds = int(w.time)
        self._label(screen, f"{seconds // 60}:{seconds % 60:02d}", (WIDTH - 10, 8), 24,
                    anchor="topright")  # fmt: skip

    def _draw_select(self, screen: pygame.Surface) -> None:
        screen.blit(self.menu_background, (0, 0))
        self._label(screen, self.title, (WIDTH // 2, 16), 48)
        self._label(screen, "Carry the key to the door", (WIDTH // 2, 74), 16)
        card_w, gap = 96, 6
        left = (WIDTH - len(self.levels) * (card_w + gap) + gap) // 2
        for i, info in enumerate(self.levels):
            rect = pygame.Rect(left + i * (card_w + gap), 110, card_w, 120)
            unlocked = self.progress.is_unlocked(i)
            pygame.draw.rect(screen, PAPER if unlocked else (200, 196, 190), rect, border_radius=6)
            if i == self.selected:
                pygame.draw.rect(screen, INK, rect.inflate(6, 6), width=3, border_radius=8)
            color = INK if unlocked else DIM
            self._label(screen, str(i + 1), (rect.centerx, rect.y + 6), 32, color=color)
            self._label(screen, info.name, (rect.centerx, rect.y + 44), 16, color=color)
            if not unlocked:
                self._label(screen, "locked", (rect.centerx, rect.y + 80), 16, color=DIM)
                continue
            best = self.progress.best(i)
            if best:
                self._label(screen, _clock(best["time"]), (rect.centerx, rect.y + 66), 16)
                for g in range(3):
                    gem = self.tiles[GEM] if g < best.get("gems", 0) else self.gem_empty
                    screen.blit(gem, (rect.centerx - 46 + g * 28, rect.y + 84))
        stand, _ = ALIENS[self.alien]
        alien = self.chars[1][stand]
        self._label(screen, self.levels[self.selected].about, (WIDTH // 2, 240), 16)
        screen.blit(alien, alien.get_rect(midbottom=(WIDTH // 2, 306)))
        self._label(screen, self.alien, (WIDTH // 2 + 40, 280), 16, anchor="topleft")
        self._hints(screen, (WIDTH // 2, 330))

    def _draw_cleared(self, screen: pygame.Surface) -> None:
        w = self.world
        panel = pygame.Rect(0, 0, 340, 190)
        panel.center = (WIDTH // 2, HEIGHT // 2 + 10)
        pygame.draw.rect(screen, PAPER, panel, border_radius=8)
        pygame.draw.rect(screen, INK, panel, width=3, border_radius=8)
        cx = panel.centerx
        self._label(screen, "Unlocked!", (cx, panel.y + 12), 32)
        rows = [
            ("time", f"Time  {_clock(w.time)}"),
            ("coins", f"Coins  {w.coins}"),
            ("gems", f"Gems  {w.gems} / {w.total_gems}"),
        ]
        for i, (name, line) in enumerate(rows):
            record = "  best!" if name in self.records else ""
            self._label(screen, line + record, (cx, panel.y + 60 + i * 26), 24)
        if self.clock - self.ended_at > INPUT_DELAY:
            self._hints(screen, (cx, panel.bottom - 22))

    def _draw_failed(self, screen: pygame.Surface) -> None:
        panel = pygame.Rect(0, 0, 300, 120)
        panel.center = (WIDTH // 2, HEIGHT // 2)
        pygame.draw.rect(screen, PAPER, panel, border_radius=8)
        pygame.draw.rect(screen, INK, panel, width=3, border_radius=8)
        self._label(screen, "Out of hearts", (panel.centerx, panel.y + 16), 32)
        if self.clock - self.ended_at > INPUT_DELAY:
            self._hints(screen, (panel.centerx, panel.bottom - 26))

    def _hints(self, screen: pygame.Surface, center: tuple[int, int]) -> None:
        draw_hints(screen, self.pad(), center, font=self.font, color=INK, outline=PAPER)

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
        """Dark text with a light border: reads on the pale sky and on dark ground."""
        text.draw(screen, message, pos, size=size, color=color, anchor=anchor, font=self.font,
                  outline=PAPER)  # fmt: skip


def _level_info(source: str) -> LevelInfo:
    header = TileMap.parse(source).header
    return LevelInfo(header.get("name", "?"), header.get("about", ""), source)


def _clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{seconds % 60:04.1f}"


GAME = Latchkey
