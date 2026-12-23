"""Slingshot: circle a station, let go at the right moment, get caught by the next one.
Hop from station to station until you reach the gold one.

Rules live in world.py (pure, tested), levels in levels.py; this module draws and handles
screens and input.
"""

import math
import random
from collections import deque

import pygame

from pigames.config import HEIGHT, WIDTH
from pigames.engine import Game, text
from pigames.engine.assets import Assets
from pigames.engine.pad import Pad, draw_hints
from pigames.engine.progress import Progress
from pigames.games.slingshot.levels import LEVELS
from pigames.games.slingshot.world import RESPAWN_DELAY, SHIPS, Hazard, Station, Status, World

assets = Assets(__file__)

SHIP_ART = ["ship_G", "ship_E", "ship_H", "ship_I", "ship_J", "ship_L"]
SHIP_STEP = 5  # degrees between pre-rotated ship frames
SPIN_FRAMES = 18  # pre-rotated frames for stations, rocks and drones
INPUT_DELAY = 0.6  # seconds before an end screen accepts input: a panic press won't skip it

CHOOSE = Pad(left_right="Level", up_down="Ship", a="Play")
PLAY = Pad(a="Launch")  # the only control: the whole phone is the button
NEXT = Pad(a="Next level", b="Levels")
DONE = Pad(a="Levels")

SPACE = (14, 16, 30)
INK = (236, 240, 252)  # text: light fill...
SHADOW = (10, 12, 24)  # ...with a dark outline
DIM = (120, 128, 160)
PANEL = (30, 34, 58)
GOLD = (255, 204, 90)
CYAN = (110, 226, 255)
ROCK = (176, 160, 150)
DRONE = (255, 110, 110)
RING = (70, 82, 124)
FLAME = (255, 190, 90)


def tinted(image: pygame.Surface, color: tuple[int, int, int]) -> pygame.Surface:
    """A copy of white art in `color`."""
    copy = image.copy()
    copy.fill((*color, 255), special_flags=pygame.BLEND_RGBA_MULT)
    return copy


def spun(image: pygame.Surface, turn: float, frames: int) -> list[pygame.Surface]:
    """`frames` copies of `image` rotated evenly through `turn` degrees."""
    return [pygame.transform.rotozoom(image, -turn * i / frames, 1) for i in range(frames)]


def dotted_ring(radius: float, color: tuple[int, int, int]) -> pygame.Surface:
    size = round(radius) * 2 + 4
    surface = pygame.Surface((size, size), pygame.SRCALPHA)
    center = size / 2
    for i in range(36):
        angle = i * math.tau / 36
        dot = (center + radius * math.cos(angle), center + radius * math.sin(angle))
        pygame.draw.circle(surface, color, dot, 1.5)
    return surface


class Slingshot(Game):
    title = "Space Slingshot"
    controls = {"launch": "j", "left": "a", "right": "d", "up": "w", "down": "s",
                "back": "k"}  # fmt: skip
    buzzes = {
        "caught": (25,),
        "crystal": (15,),
        "crash": (180,),
        "lost": (90,),
        "failed": (180, 80, 180),
        "cleared": (40, 60, 40, 60, 80),
    }

    def setup(self) -> None:
        self.font = assets.path("PixelifySans.ttf")
        self.ship_images = {name: assets.image(name) for name in SHIP_ART}
        self.ship = self.storage.get("ship", SHIP_ART[0])
        if self.ship not in SHIP_ART:
            self.ship = SHIP_ART[0]
        self._build_ship()
        # Stations, rocks and drones are 4-fold symmetric (rocks aren't, so turn them fully).
        self.stations = {
            "small": spun(tinted(assets.image("station_A"), INK), 90, SPIN_FRAMES),
            "large": spun(tinted(assets.image("station_B"), INK), 90, SPIN_FRAMES),
            "exit": spun(tinted(assets.image("station_C"), GOLD), 90, SPIN_FRAMES),
        }
        self.hazards = {
            "rock": spun(tinted(assets.image("meteor_detailedLarge"), ROCK), 360, SPIN_FRAMES),
            "pebble": spun(tinted(assets.image("meteor_detailedSmall"), ROCK), 360, SPIN_FRAMES),
            "drone": spun(tinted(assets.image("enemy_D"), DRONE), 90, SPIN_FRAMES),
        }
        crystal = assets.image("star_medium")
        self.crystal = tinted(crystal, CYAN)
        self.crystal_small = pygame.transform.smoothscale_by(self.crystal, 0.6)
        self.crystal_empty = tinted(crystal, (60, 66, 96))
        self.crystal_empty_small = pygame.transform.smoothscale_by(self.crystal_empty, 0.6)
        self.rings = {
            kind: dotted_ring(Station(0, 0, kind, exit=kind == "exit").orbit, color)
            for kind, color in (("small", RING), ("large", RING), ("exit", GOLD))
        }
        self.background = self._build_background()
        self.progress = Progress(self.storage, levels=len(LEVELS), lower_is_better={"time"})
        self.selected = self.progress.unlocked - 1
        self.state = "select"  # select -> playing -> cleared -> ...
        self.clock = 0.0
        self.ended_at = 0.0
        self.records: set[str] = set()
        self.trail: deque[tuple[float, float]] = deque(maxlen=14)

    def _build_ship(self) -> None:
        """Pre-rotate the chosen ship: frame k points at k * SHIP_STEP degrees (0 = right).
        The art points up, i.e. at -90 degrees."""
        base = tinted(self.ship_images[self.ship], INK)
        self.ship_frames = [
            pygame.transform.rotozoom(base, -(k * SHIP_STEP + 90), 1)
            for k in range(360 // SHIP_STEP)
        ]
        self.life = pygame.transform.smoothscale_by(base, 0.6)  # HUD: ships left
        self.life_lost = tinted(self.life, (60, 66, 96))

    def _build_background(self) -> pygame.Surface:
        surface = pygame.Surface((WIDTH, HEIGHT)).convert()
        surface.fill(SPACE)
        rng = random.Random(7)  # the same sky every time
        for _ in range(140):
            shade = rng.randint(50, 130)
            surface.set_at(
                (rng.randrange(WIDTH), rng.randrange(HEIGHT)), (shade, shade, shade + 30)
            )
        sparkles = [
            tinted(assets.image(name), (90, 100, 150)) for name in ("star_tiny", "star_small")
        ]
        for _ in range(16):
            sparkle = rng.choice(sparkles)
            surface.blit(sparkle, (rng.randrange(WIDTH), rng.randrange(HEIGHT)))
        return surface

    def pad(self) -> Pad:
        if self.state == "select":
            return CHOOSE
        if self.state == "playing":
            return PLAY
        return DONE if self.selected == len(LEVELS) - 1 else NEXT

    # --- screens & input ----------------------------------------------------

    def update(self, dt: float) -> None:
        self.clock += dt
        if self.state == "select":
            self._update_select()
        elif self.state == "playing":
            self._update_playing(dt)
        elif self.clock - self.ended_at > INPUT_DELAY:
            if self.input.pressed("launch"):
                if self.selected < len(LEVELS) - 1:
                    self.selected += 1
                    self._start()
                else:
                    self.state = "select"
            elif self.input.pressed("back"):
                self.state = "select"

    def _update_select(self) -> None:
        before = self.selected, self.ship
        step = self.input.pressed("right") - self.input.pressed("left")
        self.selected = max(0, min(self.progress.unlocked - 1, self.selected + step))
        turn = self.input.pressed("down") - self.input.pressed("up")
        if turn:
            self.ship = SHIP_ART[(SHIP_ART.index(self.ship) + turn) % len(SHIP_ART)]
            self.storage.set("ship", self.ship)
            self._build_ship()
        if (self.selected, self.ship) != before:
            self.effect("select")
        if self.input.pressed("launch"):
            self.effect("start")
            self._start()

    def _start(self) -> None:
        self.world = World(LEVELS[self.selected])
        self.trail.clear()
        self.state = "playing"

    def _update_playing(self, dt: float) -> None:
        self.world.step(dt, launch=self.input.pressed("launch"))
        for event in self.world.events:
            self.effect(event)
        ship = self.world.ship
        if self.world.status is Status.PLAYING and ship.station is None:
            self.trail.append((ship.x, ship.y))
        elif self.trail:
            self.trail.popleft()  # let the trail fade out behind a docked ship
        if self.world.status is Status.CLEARED:
            w = self.world
            self.records = self.progress.finish(self.selected, time=round(w.time, 1),
                                                crystals=w.crystals)  # fmt: skip
            self.state, self.ended_at = "cleared", self.clock

    # --- drawing ------------------------------------------------------------

    def draw(self, screen: pygame.Surface) -> None:
        screen.blit(self.background, (0, 0))
        if self.state == "select":
            self._draw_select(screen)
            return
        self._draw_space(screen)
        self._draw_hud(screen)
        if self.state == "cleared":
            self._draw_cleared(screen)

    def _draw_space(self, screen: pygame.Surface) -> None:
        w, clock = self.world, self.clock
        frame = int(clock * 6) % SPIN_FRAMES
        for index, station in enumerate(w.level.stations):
            kind = "exit" if station.exit else station.size
            center = _round(w.station_position(index))
            screen.blit(self.rings[kind], self.rings[kind].get_rect(center=center))
            image = self.stations[kind][frame]
            screen.blit(image, image.get_rect(center=center))
        bob = 2 * math.sin(clock * 3)
        for (x, y), taken in zip(w.level.crystals, w.taken, strict=True):
            if not taken:
                screen.blit(self.crystal, self.crystal.get_rect(center=(round(x), round(y + bob))))
        for index, hazard in enumerate(w.level.hazards):
            self._draw_hazard(screen, hazard, w.hazard_position(index))
        self._draw_trail(screen)
        if w.status is Status.CRASHED:
            self._draw_wreck(screen)
        else:
            self._draw_ship(screen)

    def _draw_hazard(
        self, screen: pygame.Surface, hazard: Hazard, pos: tuple[float, float]
    ) -> None:
        frames = self.hazards[hazard.kind]
        speed = 3 if hazard.kind == "drone" else 1.5  # drones whirr, rocks tumble
        image = frames[int(self.clock * speed * 4 + hazard.x) % SPIN_FRAMES]
        screen.blit(image, image.get_rect(center=_round(pos)))

    def _draw_trail(self, screen: pygame.Surface) -> None:
        count = len(self.trail)
        for i, point in enumerate(self.trail):
            age = (count - i) / count
            color = (255, round(190 - 120 * age), round(90 - 60 * age))
            pygame.draw.circle(screen, color, _round(point), max(1.0, 4 * (1 - age)))

    def _draw_ship(self, screen: pygame.Surface) -> None:
        w = self.world
        ship = w.ship
        if w.shield > 0 and int(self.clock * 14) % 2:
            return  # blink while shielded after a crash
        if ship.station is not None:
            if w.status is Status.PLAYING:
                self._draw_aim(screen)
        else:
            back = ship.heading + math.pi
            flicker = 9 + 3 * math.sin(self.clock * 40)
            flame = (ship.x + flicker * math.cos(back), ship.y + flicker * math.sin(back))
            pygame.draw.circle(screen, FLAME, _round(flame), 4)
        degrees = math.degrees(ship.heading)
        image = self.ship_frames[round(degrees / SHIP_STEP) % len(self.ship_frames)]
        screen.blit(image, image.get_rect(center=(round(ship.x), round(ship.y))))

    def _draw_aim(self, screen: pygame.Surface) -> None:
        """Dots along the launch line: where the ship goes if you let go now."""
        ship = self.world.ship
        dx, dy = math.cos(ship.heading), math.sin(ship.heading)
        for i in range(1, 7):
            distance = 14 + i * 12
            shade = 255 - i * 28
            dot = (ship.x + dx * distance, ship.y + dy * distance)
            pygame.draw.circle(screen, (shade, shade, round(shade * 0.6)), _round(dot), 2)

    def _draw_wreck(self, screen: pygame.Surface) -> None:
        w = self.world
        assert w.wreck is not None
        if w.ships == 0:
            self._label(screen, "Out of ships! Back to the start", (WIDTH // 2, 44), 24,
                        color=GOLD)  # fmt: skip
        elif w.lost:
            self._label(screen, "Lost in space", (WIDTH // 2, 44), 24)
        age = (w.crash_delay - w.respawn_in) / RESPAWN_DELAY  # 0 -> 1: the blast grows, fades
        if w.lost or age >= 1:
            return
        x, y = w.wreck
        pygame.draw.circle(screen, FLAME, (round(x), round(y)), round(6 + age * 30),
                           width=max(1, round(4 * (1 - age))))  # fmt: skip
        for i in range(8):
            angle = i * math.tau / 8 + 0.3
            reach = 4 + age * 40
            spark = (x + reach * math.cos(angle), y + reach * math.sin(angle))
            pygame.draw.circle(screen, (255, 230, 160), _round(spark), max(1, round(3 - 3 * age)))

    def _draw_hud(self, screen: pygame.Surface) -> None:
        w = self.world
        self._label(screen, f"Level {self.selected + 1}: {w.level.name}", (10, 6), 16,
                    anchor="topleft")  # fmt: skip
        for i, taken in enumerate(w.taken):
            image = self.crystal_small if taken else self.crystal_empty_small
            screen.blit(image, image.get_rect(center=(WIDTH // 2 - 20 + i * 20, 14)))
        for i in range(SHIPS):  # the one in play counts: all lit until the first crash
            image = self.life if i < w.ships else self.life_lost
            screen.blit(image, image.get_rect(center=(WIDTH - 110 + i * 20, 15)))
        self._label(screen, _clock(w.time, tenths=False), (WIDTH - 10, 6), 16, anchor="topright")

    def _draw_select(self, screen: pygame.Surface) -> None:
        self._label(screen, self.title, (WIDTH // 2, 14), 48)
        self._label(screen, "Circle, let go, get caught. Reach the gold station",
                    (WIDTH // 2, 70), 16, color=DIM)  # fmt: skip
        card_w, gap = 70, 6
        left = (WIDTH - len(LEVELS) * (card_w + gap) + gap) // 2
        for i in range(len(LEVELS)):
            rect = pygame.Rect(left + i * (card_w + gap), 104, card_w, 96)
            unlocked = self.progress.is_unlocked(i)
            pygame.draw.rect(screen, PANEL, rect, border_radius=6)
            border = GOLD if i == self.selected else RING
            pygame.draw.rect(screen, border, rect, width=2 if i == self.selected else 1,
                             border_radius=6)  # fmt: skip
            self._label(screen, str(i + 1), (rect.centerx, rect.y + 6), 32,
                        color=INK if unlocked else DIM)  # fmt: skip
            if not unlocked:
                self._label(screen, "locked", (rect.centerx, rect.y + 54), 16, color=DIM)
                continue
            best = self.progress.best(i)
            if best:
                self._label(screen, _clock(best["time"]), (rect.centerx, rect.y + 46), 16)
                for c in range(3):
                    got = c < best.get("crystals", 0)
                    image = self.crystal_small if got else self.crystal_empty_small
                    screen.blit(image, image.get_rect(center=(rect.centerx - 18 + c * 18,
                                                              rect.y + 80)))  # fmt: skip
        level = LEVELS[self.selected]
        self._label(screen, level.name, (WIDTH // 2, 216), 24, color=GOLD)
        self._label(screen, level.about, (WIDTH // 2, 246), 16)
        ship = self.ship_frames[270 // SHIP_STEP]  # nose up
        screen.blit(ship, ship.get_rect(center=(WIDTH // 2, 292)))
        draw_hints(screen, CHOOSE, (WIDTH // 2, 334), font=self.font, outline=SHADOW)

    def _draw_cleared(self, screen: pygame.Surface) -> None:
        w = self.world
        panel = pygame.Rect(0, 0, 320, 170)
        panel.center = (WIDTH // 2, HEIGHT // 2 + 10)
        pygame.draw.rect(screen, PANEL, panel, border_radius=8)
        pygame.draw.rect(screen, GOLD, panel, width=2, border_radius=8)
        cx = panel.centerx
        self._label(screen, "Docked!", (cx, panel.y + 12), 32, color=GOLD)
        rows = [
            ("time", f"Time  {_clock(w.time)}"),
            ("crystals", f"Crystals  {w.crystals} / {len(w.taken)}"),
        ]
        for i, (name, line) in enumerate(rows):
            record = "  best!" if name in self.records else ""
            self._label(screen, line + record, (cx, panel.y + 58 + i * 28), 24)
        if self.clock - self.ended_at > INPUT_DELAY:
            draw_hints(screen, self.pad(), (cx, panel.bottom - 22), font=self.font, outline=SHADOW)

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
        """Light text with a dark border: reads over stars, stations and trails."""
        text.draw(screen, message, pos, size=size, color=color, anchor=anchor, font=self.font,
                  outline=SHADOW)  # fmt: skip


def _round(point: tuple[float, float]) -> tuple[int, int]:
    return round(point[0]), round(point[1])


def _clock(seconds: float, *, tenths: bool = True) -> str:
    if tenths:
        return f"{int(seconds) // 60}:{seconds % 60:04.1f}"
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"  # changes once a second: cheap text


GAME = Slingshot
