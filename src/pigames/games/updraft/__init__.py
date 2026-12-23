"""Updraft: tap to climb, hold to glide, thread your plane between rock spires.

Rules live in world.py (pure, tested); this module only draws and handles input.
"""

import math
import random

import pygame

from pigames.config import HEIGHT, WIDTH
from pigames.engine import Game, text
from pigames.engine.assets import Assets
from pigames.engine.pad import Pad, draw_hints
from pigames.games.updraft.world import (
    PLANE_X,
    ROCK_HEIGHT,
    STAR_RADIUS,
    World,
)

assets = Assets(__file__)

PLANES = ["Red", "Blue", "Green", "Yellow"]
LANDS = {  # name -> (ground sprite, rock sprite)
    "Grass": ("groundGrass", "rockGrass"),
    "Dirt": ("groundDirt", "rock"),
    "Rock": ("groundRock", "rock"),
    "Ice": ("groundIce", "rockIce"),
    "Snow": ("groundSnow", "rockSnow"),
}
SETTINGS = {"Plane": PLANES, "Land": list(LANDS)}
MEDALS = [(30, "medalGold"), (15, "medalSilver"), (5, "medalBronze")]  # min score -> medal

TILT_ANGLES = range(-30, 31, 5)  # pre-rotated plane frames: rotating every frame is slow
TILT_PER_SPEED = -0.1  # degrees of nose-up per px/s of climb
PROPELLER_FPS = 15
PARALLAX = 0.25  # background scrolls slower than the rocks
RETRY_DELAY = 0.7  # seconds before a crash screen accepts input, so a panic tap doesn't skip it

READY = Pad(left_right="Change", up_down="Setting", a="Fly")
FLYING = Pad(a="Fly")  # the only control: the whole phone is the button
CRASHED = Pad(a="Fly again", b="Change plane")
POPUP_TIME = 0.7
SHAKE_TIME = 0.3

INK = (25, 40, 70)
PAPER = (250, 250, 250)


class Updraft(Game):
    title = "Little Plane"
    controls = {"fly": "j", "up": "w", "down": "s", "left": "a", "right": "d",
                "back": "k"}  # fmt: skip
    buzzes = {"star": (20,), "gold": (20, 40, 30), "crash": (180,), "record": (40, 60, 40, 60, 80)}

    def setup(self) -> None:
        self.font = assets.path("PixelifySans.ttf")
        self.background = assets.image("background")
        self.stars = {kind: assets.image(f"star{kind}") for kind in ("Bronze", "Silver", "Gold")}
        self.puff = assets.image("puffSmall")
        self.get_ready = assets.image("textGetReady")
        self.game_over = assets.image("textGameOver")
        self.medals = {name: assets.image(name) for _, name in MEDALS}
        self.choice = {
            name: self.storage.get(name, options[0]) for name, options in SETTINGS.items()
        }
        self.row = 0
        self._load_skin()
        self._reset()

    def pad(self) -> Pad:
        return {"ready": READY, "flying": FLYING}.get(self.state, CRASHED)

    def _reset(self) -> None:
        self.world = World(rng=random.Random())
        self.state = "ready"  # ready -> flying -> crashed -> ready
        self.clock = 0.0
        self.crashed_at = 0.0
        self.puffs: list[list[float]] = []  # [x, y, age]
        self.popups: list[tuple[str, float, float]] = []  # text, y, since when
        self.record = False

    def _load_skin(self) -> None:
        """(Re)load the sprites that depend on settings: only happens on the ready screen."""
        ground, rock = LANDS[self.choice["Land"]]
        self.ground = assets.image(ground)
        self.rock_up = assets.image(rock)
        self.rock_down = assets.image(f"{rock}Down")
        frames = [assets.image(f"plane{self.choice['Plane']}{n}") for n in (1, 2, 3)]
        self.plane = {
            angle: [pygame.transform.rotozoom(frame, angle, 1) for frame in frames]
            for angle in TILT_ANGLES
        }

    # --- input & state ----------------------------------------------------

    def update(self, dt: float) -> None:
        self.clock += dt
        if self.state == "ready":
            self._update_ready()
        elif self.state == "flying":
            self._update_flying(dt)
        elif self.clock - self.crashed_at > RETRY_DELAY:
            if self.input.pressed("fly"):
                self._reset()
                self._take_off()
            elif self.input.pressed("back"):
                self.effect("select")
                self._reset()
        self._update_puffs(dt)

    def _update_ready(self) -> None:
        if self.input.pressed("up") or self.input.pressed("down"):
            self.row = (self.row + (1 if self.input.pressed("down") else -1)) % len(SETTINGS)
            self.effect("select")
        step = self.input.pressed("right") - self.input.pressed("left")
        if step:
            name = list(SETTINGS)[self.row]
            options = SETTINGS[name]
            self.choice[name] = options[(options.index(self.choice[name]) + step) % len(options)]
            self.storage.set(name, self.choice[name])
            self._load_skin()
            self.effect("select")
        if self.input.pressed("fly"):
            self._take_off()

    def _take_off(self) -> None:
        self.state = "flying"
        self.world.step(0, flap=True, glide=True)
        self._flap()

    def _update_flying(self, dt: float) -> None:
        flap = self.input.pressed("fly")
        if flap:
            self._flap()
        before = self.world.score
        self.world.step(dt, flap=flap, glide=self.input.held("fly"))
        for event in self.world.events:
            self.effect(event)
        if (won := self.world.score - before) > 1 or "star" in self.world.events:
            self.popups.append((f"+{won}", self.world.y - 34, self.clock))
        if self.popups and self.clock - self.popups[0][2] > POPUP_TIME:
            self.popups.pop(0)
        if not self.world.alive:
            self.state, self.crashed_at = "crashed", self.clock
            if self.world.score > self.best:
                self.storage.set("best", self.world.score)
                self.record = True
                self.effect("record")

    def _flap(self) -> None:
        self.effect("flap")
        if len(self.puffs) < 12:
            self.puffs.append([PLANE_X - 22, self.world.y + 4, 0.0])

    def _update_puffs(self, dt: float) -> None:
        drift = self.world.speed * dt if self.state == "flying" else 0
        for puff in self.puffs:
            puff[0] -= drift + 20 * dt
            puff[2] += dt
        self.puffs = [puff for puff in self.puffs if puff[2] < 0.6]

    @property
    def best(self) -> int:
        return self.storage.get("best", 0)

    # --- drawing ------------------------------------------------------------

    def draw(self, screen: pygame.Surface) -> None:
        shake = SHAKE_TIME - (self.clock - self.crashed_at) if self.state == "crashed" else 0
        jolt = round(20 * shake * math.sin(self.clock * 70)) if shake > 0 else 0
        self._draw_scrolling(screen, self.background, PARALLAX, y=HEIGHT - 384 + 10 + jolt)
        self._draw_rocks_and_stars(screen)
        self._draw_scrolling(screen, self.ground, 1.0, y=HEIGHT - self.ground.get_height())
        self._draw_puffs(screen)
        self._draw_plane(screen)
        for message, y, since in self.popups:
            rise = round((self.clock - since) * 40)
            self._label(screen, message, (PLANE_X + 24, round(y) - rise), size=24)
        if self.state == "ready":
            self._draw_ready(screen)
        elif self.state == "flying":
            self._label(screen, str(self.world.score), (WIDTH // 2, 12), size=48)
        else:
            self._draw_crashed(screen)

    def _draw_scrolling(
        self, screen: pygame.Surface, image: pygame.Surface, rate: float, y: int
    ) -> None:
        width = image.get_width()
        x = -int(self.world.distance * rate) % width - width
        while x < WIDTH:
            screen.blit(image, (x, y))
            x += width

    def _draw_rocks_and_stars(self, screen: pygame.Surface) -> None:
        for gate in self.world.gates:
            x = round(gate.x)
            if gate.bottom_tip is not None:
                screen.blit(self.rock_up, (x, round(gate.bottom_tip)))
            if gate.top_tip is not None:
                screen.blit(self.rock_down, (x, round(gate.top_tip) - ROCK_HEIGHT))
            if gate.star:
                bob = 3 * math.sin(self.clock * 2 * math.pi)
                pos = (round(gate.tip_x) - STAR_RADIUS, round(gate.star.y + bob) - STAR_RADIUS)
                screen.blit(self.stars[gate.star.kind], pos)

    def _draw_puffs(self, screen: pygame.Surface) -> None:
        for x, y, age in self.puffs:
            self.puff.set_alpha(int(255 * (1 - age / 0.6)))
            screen.blit(self.puff, (round(x), round(y - age * 15)))
        self.puff.set_alpha(255)

    def _draw_plane(self, screen: pygame.Surface) -> None:
        if self.state == "ready":  # hover gently while waiting
            y = HEIGHT / 2 + 6 * math.sin(self.clock * 2)
            angle = 0
        else:  # nose follows the climb, snapped to a pre-rotated angle
            y = self.world.y
            angle = round(self.world.vy * TILT_PER_SPEED / 5) * 5
            angle = max(TILT_ANGLES[0], min(TILT_ANGLES[-1], angle))
        frames = self.plane[angle]
        frame = (
            frames[0] if self.state == "crashed" else frames[int(self.clock * PROPELLER_FPS) % 3]
        )
        screen.blit(frame, frame.get_rect(center=(PLANE_X, round(y))))

    def _draw_ready(self, screen: pygame.Surface) -> None:
        center = WIDTH // 2
        screen.blit(self.get_ready, self.get_ready.get_rect(midtop=(center, 24)))
        for row, (name, value) in enumerate(self.choice.items()):
            selected = row == self.row
            label = f"{name}  < {value} >" if selected else f"{name}  {value}"
            self._label(screen, label, (center + 60, 150 + row * 32), size=24, faded=not selected)
        self._label(screen, f"Best {self.best}", (center + 60, 230), size=16)
        self._label(screen, "Tap to climb, hold to glide", (center, 274), size=24)
        draw_hints(screen, READY, (center, 322), font=self.font, color=INK, outline=PAPER)

    def _draw_crashed(self, screen: pygame.Surface) -> None:
        center = WIDTH // 2
        screen.blit(self.game_over, self.game_over.get_rect(midtop=(center, 40)))
        score = self.world.score
        medal = next((name for threshold, name in MEDALS if score >= threshold), None)
        if medal:
            screen.blit(self.medals[medal], self.medals[medal].get_rect(center=(center - 90, 150)))
        self._label(screen, f"Score {score}", (center + 20, 120), size=32)
        best = "New best!" if self.record else f"Best {self.best}"
        self._label(screen, best, (center + 20, 160), size=24)
        if self.clock - self.crashed_at > RETRY_DELAY:
            draw_hints(screen, CRASHED, (center, 240), font=self.font, color=INK, outline=PAPER)

    def _label(
        self,
        screen: pygame.Surface,
        message: str,
        pos: tuple[int, int],
        *,
        size: int,
        faded: bool = False,
    ) -> None:
        """Dark text with a light border: reads on both the pale sky and the dark rocks."""
        color = (95, 125, 160) if faded else INK
        text.draw(screen, message, pos, size=size, color=color, anchor="midtop", font=self.font,
                  outline=PAPER)  # fmt: skip


GAME = Updraft
