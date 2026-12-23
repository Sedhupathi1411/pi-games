"""Midway: a fairground shooting stall. Steer the sights, read the wind, chain colours.

Rules live in world.py (pure, tested); this module only draws and handles input.
"""

import math
import random

import pygame

from pigames.config import HEIGHT, WIDTH
from pigames.engine import Game, text
from pigames.engine.assets import Assets
from pigames.engine.pad import Pad, draw_hints
from pigames.games.midway.world import (
    CLIP,
    LANES,
    RELOAD_TIME,
    WHITE,
    Shot,
    World,
)

assets = Assets(__file__)

MENU = Pad(left_right="Change", up_down="Setting", a="Start")
PLAY = Pad(aim="Aim", a="Fire", b="Reload")
NEXT = Pad(a="Next round")
OVER = Pad(a="Play again", b="Menu")

SETTINGS = {"Aim": ["Normal", "Fast", "Slow"], "Round": ["45s", "60s", "30s"]}
AIM_SPEEDS = {"Slow": 0.75, "Normal": 1.0, "Fast": 1.3}

# Layout: strips of cover in front of each lane (top edge y; their waves dip ~20 px below it).
GRASS_Y, WATER1_Y, WATER2_Y = 150, 222, 290
COUNTER_Y = 330
SPRITE_PREFIX = ("target", "duck", "plate")  # per lane, back to front
STICKS = ("stick_wood", "stick_woodFixed", "stick_metal")
TREES = (
    ("tree_oak", 60, 52),
    ("tree_pine", 250, 40),
    ("tree_oak", 420, 60),
    ("tree_pine", 560, 30),
)
WAVE_SWAY = 8  # px the water strips sway sideways

INTRO_TIME, GO_TIME = 1.4, 0.6  # READY? then GO!
RESULT_DELAY = 0.8  # before the round-over screen accepts input, so a late shot doesn't skip it
POPUP_TIME, MARK_TIME = 0.8, 0.5
RECOIL_TIME = 0.08
LAST_SECONDS = 6  # the clock ticks aloud at the end of a round
BLINK_HZ = 4

INK = (60, 40, 30)
PAPER = (255, 248, 230)
RED = (205, 50, 30)
GOLD = (255, 204, 0)


class Strip:
    """Cover in front of a lane: tiles side by side with a wavy top. Only the top needs slow
    blending with what is behind it; the rest is solid."""

    def __init__(self, tiles: list[pygame.Surface], below: int) -> None:
        self.period = sum(tile.get_width() for tile in tiles)
        height = min(tiles[0].get_height(), below)
        width = WIDTH + self.period
        whole = pygame.Surface((width, height), pygame.SRCALPHA)
        x, n = 0, 0
        while x < width:
            whole.blit(tiles[n % len(tiles)], (x, 0))
            x, n = x + tiles[n % len(tiles)].get_width(), n + 1
        solid = height
        while solid > 0 and all(whole.get_at((x, solid - 1)).a == 255 for x in range(width)):
            solid -= 1
        self.solid = solid  # first row without holes
        self.top = whole.subsurface((0, 0, width, solid)).copy() if solid else None
        self.rest = whole.subsurface((0, solid, width, height - solid)).convert()

    def draw(self, screen: pygame.Surface, y: int, offset: int) -> None:
        area = (-offset % self.period, 0, WIDTH, HEIGHT)
        if self.top:
            screen.blit(self.top, (0, y), area)
        screen.blit(self.rest, (0, y + self.solid), area)


class Midway(Game):
    title = "Shooting Gallery"
    controls = {"up": "w", "down": "s", "left": "a", "right": "d", "fire": "j", "reload": "k"}
    buzzes = {
        "hit": (20,),
        "bullseye": (25, 40, 40),
        "white": (200,),
        "cleared": (40, 60, 40, 60, 80),
        "failed": (180, 80, 180),
    }

    def setup(self) -> None:
        self.font = assets.path("LilitaOne.ttf")
        self.choice = {
            name: self.storage.get(name, options[0]) for name, options in SETTINGS.items()
        }
        self.row = 0
        self._load_art()
        self.clouds = [[80.0, 52.0], [330.0, 70.0], [520.0, 48.0]]  # [x, y], drift with the wind
        self._new_run(demo=True)

    def pad(self) -> Pad:
        return {"menu": MENU, "result": NEXT, "over": OVER}.get(self.state, PLAY)

    def _load_art(self) -> None:
        self.backdrop = pygame.Surface((WIDTH, HEIGHT)).convert()
        wood = assets.image("bg_wood")
        for x in range(0, WIDTH, wood.get_width()):
            for y in range(0, HEIGHT, wood.get_height()):
                self.backdrop.blit(wood, (x, y))
        self.wood = wood
        self.trees = [(assets.image(name), x, y) for name, x, y in TREES]
        self.cloud_art = [assets.image("cloud1"), assets.image("cloud2")]
        self.grass = [assets.image("grass1"), assets.image("grass2")]
        self.water = [assets.image("water1"), assets.image("water2")]
        self.grass_strip = Strip(self.grass, below=WATER1_Y - GRASS_Y + 40)
        self.water_strips = [Strip([image], below=80) for image in self.water]
        curtain = assets.image("curtain")
        self.curtains = (curtain, pygame.transform.flip(curtain, True, False))
        self.valance = assets.image("curtain_straight")
        self.rope = assets.image("curtain_rope")
        # Lane sprites by colour, facing the way their lane slides.
        self.sprites: list[dict[str, pygame.Surface]] = []
        for prefix, lane in zip(SPRITE_PREFIX, LANES, strict=True):
            colours = ("yellow", "brown", WHITE) if prefix == "duck" else ("red", "blue", WHITE)
            art = {c: assets.image(f"{prefix}_{c}") for c in colours}
            if lane.direction < 0:
                art = {c: pygame.transform.flip(image, True, False) for c, image in art.items()}
            self.sprites.append(art)
        self.sticks = [assets.image(name) for name in STICKS]
        self.mark = assets.image("shot_grey_small")
        self.rifle = assets.image("rifle")
        self.sights = assets.image("crosshair_white_large")
        self.sights_out = assets.image("crosshair_outline_large")
        self.bullet = assets.image("icon_bullet_gold_long")
        self.bullet_empty = assets.image("icon_bullet_empty_long")
        self.digits = [assets.image(f"text_{n}_small") for n in range(10)]
        self.cross = assets.image("text_cross_small")
        self.icon = assets.image("icon_target")
        self.words = {w: assets.image(f"text_{w}") for w in ("ready", "go", "timeup", "gameover")}
        self.arrows = self._arrows()
        self.panel = pygame.Surface((440, 190), pygame.SRCALPHA)  # behind overlay text
        pygame.draw.rect(self.panel, (40, 24, 14, 190), self.panel.get_rect(), border_radius=16)
        self.menu_panel = pygame.Surface((520, 250), pygame.SRCALPHA)
        pygame.draw.rect(
            self.menu_panel, (40, 24, 14, 190), self.menu_panel.get_rect(), border_radius=16
        )
        self.chain_icons = {  # tiny versions of each colour for the chain indicator
            "red": pygame.transform.rotozoom(self.sprites[0]["red"], 0, 0.4),
            "blue": pygame.transform.rotozoom(self.sprites[0]["blue"], 0, 0.4),
            "yellow": pygame.transform.rotozoom(assets.image("duck_yellow"), 0, 0.5),
            "brown": pygame.transform.rotozoom(assets.image("duck_brown"), 0, 0.5),
        }

    @staticmethod
    def _arrows() -> dict[int, pygame.Surface]:
        """The wind arrow, pointing right (+1) and left (-1): white with a dark outline."""
        right = pygame.Surface((40, 24), pygame.SRCALPHA)
        points = [(2, 8), (24, 8), (24, 2), (38, 12), (24, 22), (24, 16), (2, 16)]
        pygame.draw.polygon(right, PAPER, points)
        pygame.draw.polygon(right, INK, points, 2)
        return {1: right, -1: pygame.transform.flip(right, True, False)}

    def _new_run(self, *, demo: bool = False) -> None:
        duration = float(self.choice["Round"].removesuffix("s"))
        self.world = World(
            rng=random.Random(),
            duration=duration,
            aim_speed=AIM_SPEEDS[self.choice["Aim"]],
        )
        self.state = "menu" if demo else "intro"
        self.clock = 0.0
        self.state_at = 0.0
        self.popups: list[tuple[Shot, float]] = []
        self.marks: list[tuple[float, float, float]] = []
        self.fired_at = -1.0
        self.new_best = False

    def _enter(self, state: str) -> None:
        self.state, self.state_at = state, self.clock

    # --- input & state ------------------------------------------------------------

    def update(self, dt: float) -> None:
        self.clock += dt
        since = self.clock - self.state_at
        if self.state == "menu":
            self._update_menu()
            self.world.step(dt)  # the stall runs behind the menu
        elif self.state == "intro":
            self.world.step(dt, dx=self._dx(), dy=self._dy(), dragged=self.input.dragged)
            self.world.time_left = self.world.duration  # the clock waits for GO
            if since > INTRO_TIME + GO_TIME:
                self._enter("play")
            elif since > INTRO_TIME >= since - dt:
                self.effect("go")
        elif self.state == "play":
            self._update_play(dt)
        elif since > RESULT_DELAY and self.input.pressed("fire"):
            self.effect("start")
            if self.state == "result":
                self.world = self.world.next_round()
                self.popups.clear()
                self._enter("intro")
            else:
                self._new_run()
        elif since > RESULT_DELAY and self.state == "over" and self.input.pressed("reload"):
            self.effect("select")
            self._new_run(demo=True)
        self._update_effects(dt)

    def _update_menu(self) -> None:
        if self.input.pressed("up") or self.input.pressed("down"):
            self.row = (self.row + (1 if self.input.pressed("down") else -1)) % len(SETTINGS)
            self.effect("select")
        step = self.input.pressed("right") - self.input.pressed("left")
        if step:
            name = list(SETTINGS)[self.row]
            options = SETTINGS[name]
            self.choice[name] = options[(options.index(self.choice[name]) + step) % len(options)]
            self.storage.set(name, self.choice[name])
            self.effect("select")
        if self.input.pressed("fire"):
            self.effect("start")
            self._new_run()

    def _update_play(self, dt: float) -> None:
        world = self.world
        reloading, calm = world.gun.reloading, not world.wind.warning
        seconds = math.ceil(world.time_left)
        world.step(
            dt,
            dx=self._dx(),
            dy=self._dy(),
            dragged=self.input.dragged,
            fire=self.input.pressed("fire"),
            reload=self.input.pressed("reload"),
        )
        if world.gun.reloading and not reloading:
            self.effect("reload")
        if calm and world.wind.warning:
            self.effect("gust")
        if math.ceil(world.time_left) < seconds <= LAST_SECONDS:
            self.effect("tick")
        for shot in world.shots:
            self.effect("shot")
            if shot.kind != "miss":
                self.effect(shot.kind)
            self.fired_at = self.clock
            self.marks.append((shot.x, shot.y, self.clock))
            if shot.kind != "miss":
                self.popups.append((shot, self.clock))
        if world.over:
            self._round_over()

    def _round_over(self) -> None:
        world = self.world
        if world.passed:
            self._enter("result")
            self.effect("cleared")
        else:
            self.new_best = world.total > self.storage.get("best", 0)
            if self.new_best:
                self.storage.set("best", world.total)
            self._enter("over")
            self.effect("failed")
        if world.number > self.storage.get("best_round", 0) and world.passed:
            self.storage.set("best_round", world.number)

    def _dx(self) -> int:
        return self.input.held("right") - self.input.held("left")

    def _dy(self) -> int:
        return self.input.held("down") - self.input.held("up")

    def _update_effects(self, dt: float) -> None:
        drift = self.world.wind.value * 6 * dt
        for cloud in self.clouds:
            cloud[0] = (cloud[0] + drift + 160) % (WIDTH + 160) - 160
        if self.popups and self.clock - self.popups[0][1] > POPUP_TIME:
            self.popups.pop(0)
        if self.marks and self.clock - self.marks[0][2] > MARK_TIME:
            self.marks.pop(0)

    # --- drawing -------------------------------------------------------------------

    def draw(self, screen: pygame.Surface) -> None:
        self._draw_stall(screen)
        for mark_x, mark_y, _ in self.marks:
            screen.blit(self.mark, self.mark.get_rect(center=(round(mark_x), round(mark_y))))
        self._draw_popups(screen)
        if self.state != "menu":
            self._draw_rifle(screen)
        self._draw_curtains(screen)
        self._draw_wind(screen)
        if self.state == "menu":
            self._draw_menu(screen)
            return
        self._draw_hud(screen)
        self._draw_sights(screen)
        since = self.clock - self.state_at
        if self.state in ("result", "over") or (self.state == "intro" and since < INTRO_TIME):
            screen.blit(self.panel, self.panel.get_rect(midtop=(WIDTH // 2, 76)))
        if self.state == "intro":
            self._draw_intro(screen, since)
        elif self.state == "result":
            self._draw_result(screen, since)
        elif self.state == "over":
            self._draw_over(screen, since)

    def _draw_stall(self, screen: pygame.Surface) -> None:
        screen.blit(self.backdrop, (0, 0))
        for (x, y), art in zip(self.clouds, self.cloud_art * 2, strict=False):
            screen.blit(art, (round(x), round(y)))
        for art, x, y in self.trees:
            screen.blit(art, (x, y))
        sway = WAVE_SWAY * math.sin(self.world.time * 1.3)
        self._draw_lane(screen, 0)
        self.grass_strip.draw(screen, GRASS_Y, 0)
        self._draw_lane(screen, 1)
        self.water_strips[0].draw(screen, WATER1_Y, round(sway))
        self._draw_lane(screen, 2)
        self.water_strips[1].draw(screen, WATER2_Y, round(-sway) - 30)
        for x in range(0, WIDTH, self.wood.get_width()):
            screen.blit(self.wood, (x, COUNTER_Y))
        pygame.draw.line(screen, INK, (0, COUNTER_Y), (WIDTH, COUNTER_Y), 3)

    def _draw_lane(self, screen: pygame.Surface, index: int) -> None:
        art, stick = self.sprites[index], self.sticks[index]
        for target in self.world.lanes[index]:
            x, y = round(target.x), round(self.world.target_y(index, target))
            sprite = art[target.colour]
            half = sprite.get_height() // 2
            screen.blit(stick, stick.get_rect(midtop=(x, y + half - 6)))
            screen.blit(sprite, sprite.get_rect(center=(x, y)))

    def _draw_curtains(self, screen: pygame.Surface) -> None:
        left, right = self.curtains
        screen.blit(left, (-20, 0))
        screen.blit(right, (WIDTH - right.get_width() + 20, 0))
        for x in range(0, WIDTH, self.valance.get_width()):
            screen.blit(self.valance, (x, -6))

    def _draw_rifle(self, screen: pygame.Surface) -> None:
        aim = self.world.crosshair
        kick = 6 if self.clock - self.fired_at < RECOIL_TIME else 0
        x = round(WIDTH / 2 + (aim.x - WIDTH / 2) * 0.55 + 40)
        y = round(HEIGHT - 104 + (aim.y - 190) * 0.15 + kick)
        screen.blit(self.rifle, self.rifle.get_rect(midtop=(x, y)))

    def _draw_sights(self, screen: pygame.Surface) -> None:
        aim = self.world.crosshair
        pos = (round(aim.x), round(aim.y))
        screen.blit(self.sights_out, self.sights_out.get_rect(center=pos))
        screen.blit(self.sights, self.sights.get_rect(center=pos))

    def _draw_popups(self, screen: pygame.Surface) -> None:
        for shot, at in self.popups:
            rise = round((self.clock - at) * 40)
            pos = (round(shot.x), round(shot.y) - 28 - rise)
            if shot.kind == "white":
                self._label(screen, "-5s", pos, size=24, color=RED)
            else:
                color = GOLD if shot.kind == "bullseye" else PAPER
                self._label(screen, f"+{shot.points}", pos, size=24, color=color, ink=INK)

    def _draw_wind(self, screen: pygame.Surface) -> None:
        """Arrow + strength, top centre. Blinks the coming value before a gust lands."""
        wind = self.world.wind
        value = wind.value
        if wind.coming is not None:
            if int(self.clock * BLINK_HZ * 2) % 2:
                return
            value = wind.coming
        cx = WIDTH // 2
        self._label(screen, "WIND", (cx - 40, 6), size=16, color=PAPER, ink=INK)
        if value:
            arrow = self.arrows[1 if value > 0 else -1]
            screen.blit(arrow, arrow.get_rect(midleft=(cx - 18, 16)))
        self._number(screen, abs(value), (cx + 28, 5))

    def _draw_hud(self, screen: pygame.Surface) -> None:
        world = self.world
        screen.blit(self.icon, (56, 4))
        self._number(screen, world.score, (78, 5))
        self._label(screen, f"/ {world.goal}", (78, 28), size=16, color=PAPER, ink=INK,
                    anchor="topleft")  # fmt: skip
        self._number(screen, math.ceil(world.time_left), (WIDTH - 56, 5), align="right")
        if world.chain >= 2 and world.chain_colour:
            icon = self.chain_icons[world.chain_colour]
            screen.blit(icon, icon.get_rect(midleft=(56, 62)))
            screen.blit(self.cross, (60 + icon.get_width(), 52))
            self._number(screen, world.multiplier, (62 + icon.get_width() + 18, 52))
        self._draw_ammo(screen)

    def _draw_ammo(self, screen: pygame.Surface) -> None:
        gun = self.world.gun
        loaded = gun.ammo
        if gun.reloading:  # bullets slot back in one by one
            loaded = int(CLIP * (1 - gun.reload_left / RELOAD_TIME))
        step = self.bullet.get_width() + 3
        x0 = WIDTH - 60 - CLIP * step
        for n in range(CLIP):
            screen.blit(self.bullet if n < loaded else self.bullet_empty, (x0 + n * step, 334))
        if gun.ammo == 0 and not gun.reloading:
            self._label(screen, "Reload!", (x0 - 8, 336), size=16, color=PAPER, ink=INK,
                        anchor="topright")  # fmt: skip

    def _number(
        self, screen: pygame.Surface, value: int, pos: tuple[int, int], *, align: str = "left"
    ) -> None:
        """Kenney's own digit sprites: no font rendering at all."""
        digits = str(value)
        width = sum(self.digits[int(d)].get_width() - 2 for d in digits)
        x = pos[0] - width if align == "right" else pos[0]
        for d in digits:
            image = self.digits[int(d)]
            screen.blit(image, (x, pos[1]))
            x += image.get_width() - 2

    def _banner(self, screen: pygame.Surface, image: pygame.Surface, y: int) -> None:
        screen.blit(image, image.get_rect(midtop=(WIDTH // 2, y)))

    def _draw_intro(self, screen: pygame.Surface, since: float) -> None:
        if since < INTRO_TIME:
            self._banner(screen, self.words["ready"], 110)
            self._label(screen, f"Round {self.world.number}", (WIDTH // 2, 160), size=32)
            self._label(screen, f"Score {self.world.goal} to go on", (WIDTH // 2, 198), size=24)
        else:
            self._banner(screen, self.words["go"], 130)

    def _draw_result(self, screen: pygame.Surface, since: float) -> None:
        world = self.world
        self._banner(screen, self.words["timeup"], 90)
        self._label(screen, f"Round {world.number}: {world.score} / {world.goal}",
                    (WIDTH // 2, 145), size=32)  # fmt: skip
        self._label(screen, f"Total {world.total}", (WIDTH // 2, 185), size=24)
        if since > RESULT_DELAY:
            self._hints(screen, 236)

    def _draw_over(self, screen: pygame.Surface, since: float) -> None:
        world = self.world
        self._banner(screen, self.words["gameover"], 80)
        self._label(screen, f"Round {world.number}: {world.score} / {world.goal}",
                    (WIDTH // 2, 135), size=24)  # fmt: skip
        title = "New best!" if self.new_best else f"Best {self.storage.get('best', 0)}"
        self._label(screen, f"Total {world.total}", (WIDTH // 2, 168), size=32)
        self._label(screen, title, (WIDTH // 2, 208), size=24, color=GOLD)
        if since > RESULT_DELAY:
            self._hints(screen, 252)

    def _hints(self, screen: pygame.Surface, y: int) -> None:
        draw_hints(screen, self.pad(), (WIDTH // 2, y), font=self.font, color=PAPER, outline=INK)

    def _draw_menu(self, screen: pygame.Surface) -> None:
        cx = WIDTH // 2
        screen.blit(self.menu_panel, self.menu_panel.get_rect(midtop=(cx, 52)))
        self._label(screen, self.title, (cx, 66), size=48, color=GOLD)
        for row, (name, value) in enumerate(self.choice.items()):
            selected = row == self.row
            label = f"{name}  < {value} >" if selected else f"{name}  {value}"
            color = PAPER if selected else (200, 180, 150)
            self._label(screen, label, (cx, 150 + row * 32), size=24, color=color)
        best, rounds = self.storage.get("best", 0), self.storage.get("best_round", 0)
        self._label(screen, f"Best {best}   Rounds cleared {rounds}", (cx, 222), size=16)
        self._label(screen, "Aim into the wind. Same colour in a row multiplies.", (cx, 252),
                    size=16)  # fmt: skip
        self._label(screen, "Never shoot white!", (cx, 274), size=16, color=GOLD)
        self._hints(screen, 344)

    def _label(
        self,
        screen: pygame.Surface,
        message: str,
        pos: tuple[int, int],
        *,
        size: int,
        color: tuple[int, int, int] = PAPER,
        ink: tuple[int, int, int] = INK,
        anchor: text.Anchor = "midtop",
    ) -> None:
        """Light text with a dark border: reads on the wood, the curtains and the sky."""
        text.draw(screen, message, pos, size=size, color=color, anchor=anchor, font=self.font,
                  outline=ink, smooth=True)  # fmt: skip


GAME = Midway
