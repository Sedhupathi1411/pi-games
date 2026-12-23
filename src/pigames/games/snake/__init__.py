"""Snake: eat, grow, don't bite yourself. The edges of the screen are joined.

Rules live in world.py (pure, tested); this module only draws and handles input.
"""

import math

import pygame

from pigames.config import HEIGHT, WIDTH
from pigames.engine import Game, text
from pigames.engine.assets import Assets
from pigames.engine.pad import Pad, draw_hints
from pigames.games.snake.world import CELL, COLS, DIRECTIONS, ROWS, Board, Cell

assets = Assets(__file__)

PLAY = Pad(left_right="Turn", up_down="Turn")
OVER = Pad(a="Play again")
RETRY_DELAY = 0.8  # seconds before the end screen accepts input: a panic press won't skip it
POPUP_TIME = 0.7

GRASS = ((38, 70, 58), (42, 77, 63))
BODY, STRIPE = (120, 220, 110), (92, 190, 92)
DEAD, DEAD_STRIPE = (150, 160, 150), (130, 140, 130)
APPLE, GOLD, LEAF = (235, 70, 70), (255, 205, 70), (120, 200, 90)
INK, PAPER = (18, 34, 30), (250, 248, 240)
RADIUS = CELL // 2 - 1


class Snake(Game):
    title = "Snake"
    controls = {"up": "w", "down": "s", "left": "a", "right": "d", "again": "j"}
    buzzes = {"eat": (20,), "gold": (25, 40, 40), "crash": (200,), "record": (40, 60, 40, 60, 80)}

    def setup(self) -> None:
        self.font = assets.path("PixelifySans.ttf")
        self.grass = pygame.Surface((WIDTH, HEIGHT)).convert()
        for col in range(COLS):
            for row in range(ROWS):
                self.grass.fill(GRASS[(col + row) % 2], (col * CELL, row * CELL, CELL, CELL))
        self.clock = 0.0
        self._reset()

    def _reset(self) -> None:
        self.board = Board()
        self.state = "ready"  # ready -> playing -> over -> ready
        self.timer = 0.0
        self.over_at = 0.0
        self.record = False
        self.popup: tuple[str, Cell, float] | None = None  # text, where, since when

    def pad(self) -> Pad:
        return OVER if self.state == "over" and self._waited else PLAY

    @property
    def best(self) -> int:
        return self.storage.get("best", 0)

    @property
    def _waited(self) -> bool:
        return self.clock - self.over_at > RETRY_DELAY

    # --- input & state ----------------------------------------------------

    def update(self, dt: float) -> None:
        self.clock += dt
        if self.state == "over":
            if self._waited and self.input.pressed("again"):
                self.effect("start")
                self._reset()
            return
        for name, direction in DIRECTIONS.items():
            if not self.input.pressed(name):
                continue
            if self.state == "ready":
                self.state = "playing"
                self.board.begin(direction)
                self.effect("start")
            else:
                self.board.turn(direction)
        if self.state == "playing":
            self.timer += dt
            while self.timer >= self.board.step_seconds and self.state == "playing":
                self.timer -= self.board.step_seconds
                self._step()

    def _step(self) -> None:
        before = self.board.score
        self.board.step()
        for event in self.board.events:
            self.effect(event)
        if won := self.board.score - before:
            self.popup = (f"+{won}", self.board.body[0], self.clock)
        if not self.board.alive:
            self.state, self.over_at = "over", self.clock
            if self.board.score > self.best:
                self.storage.set("best", self.board.score)
                self.record = True
                self.effect("record")

    # --- drawing ----------------------------------------------------------

    def draw(self, screen: pygame.Surface) -> None:
        screen.blit(self.grass, (0, 0))
        if self.state != "ready":
            self._draw_food(screen)
        self._draw_snake(screen)
        if self.popup and self.clock - self.popup[2] < POPUP_TIME:
            message, (col, row), since = self.popup
            rise = round((self.clock - since) * 40)
            self._label(
                screen,
                message,
                (min(WIDTH - 24, max(24, col * CELL + 10)), max(30, row * CELL - 24) - rise),
                24,
            )
        center = WIDTH // 2
        if self.state == "ready":
            self._label(screen, self.title, (center, 50), 48)
            self._label(screen, "Flick to start", (center, 112), 24)
            self._label(screen, f"Best {self.best}", (center, 250), 24)
            return
        self._label(screen, str(self.board.score), (center, 8), 32)
        if self.state == "over" and self._waited:
            self._draw_over(screen)

    def _draw_food(self, screen: pygame.Surface) -> None:
        col, row = self.board.food
        x, y = col * CELL + CELL // 2, row * CELL + CELL // 2 + 1
        golden = self.board.golden
        swell = 1 + round(math.sin(self.clock * 6)) if golden else 0
        pygame.draw.circle(screen, GOLD if golden else APPLE, (x, y), 7 + swell)
        pygame.draw.circle(screen, PAPER, (x - 3, y - 3), 2)
        pygame.draw.line(screen, LEAF, (x, y - 6), (x + 4, y - 10), 3)

    def _draw_snake(self, screen: pygame.Surface) -> None:
        """Whole cells, except the head and tail, which slide so that it moves smoothly."""
        board = self.board
        if not board.alive and int((self.clock - self.over_at) * 8) % 2 and not self._waited:
            return
        done = min(1.0, self.timer / board.step_seconds) if self.state == "playing" else 1.0
        colors = (BODY, STRIPE) if board.alive else (DEAD, DEAD_STRIPE)
        cells = list(board.body)
        points = [_center(cell) for cell in cells]
        (dx, dy), (x, y) = board.direction, points[0]
        points[0] = (x - dx * CELL * (1 - done), y - dy * CELL * (1 - done))
        tail = board.old_tail
        if tail is not None and _touching(tail, cells[-1]) and board.alive and done < 1:
            (tx, ty), (x, y) = _center(tail), points[-1]
            cells.append(tail)
            points.append((tx + (x - tx) * done, ty + (y - ty) * done))
        for index in range(len(cells) - 1, -1, -1):
            color = colors[sum(cells[index]) % 2]  # by place, or stripes would jump each step
            if index and math.dist(points[index], points[index - 1]) <= CELL * 1.01:
                self._draw_link(screen, color, points[index], points[index - 1])
            pygame.draw.circle(screen, color, _round(points[index]), RADIUS)
        self._draw_face(screen, points[0])

    @staticmethod
    def _draw_link(
        screen: pygame.Surface,
        color: tuple[int, int, int],
        a: tuple[float, float],
        b: tuple[float, float],
    ) -> None:
        left, top = min(a[0], b[0]), min(a[1], b[1])
        width, height = abs(a[0] - b[0]), abs(a[1] - b[1])
        if width > height:
            rect = (round(left), round(top) - RADIUS, round(width), RADIUS * 2)
        else:
            rect = (round(left) - RADIUS, round(top), RADIUS * 2, round(height))
        pygame.draw.rect(screen, color, rect)

    def _draw_face(self, screen: pygame.Surface, head: tuple[float, float]) -> None:
        (dx, dy), (x, y) = self.board.direction, head
        for side in (-1, 1):
            eye = (x + dx * 3 - dy * 5 * side, y + dy * 3 + dx * 5 * side)
            pygame.draw.circle(screen, PAPER, _round(eye), 4)
            pygame.draw.circle(screen, INK, _round((eye[0] + dx * 2, eye[1] + dy * 2)), 2)

    def _draw_over(self, screen: pygame.Surface) -> None:
        center = WIDTH // 2
        self._label(screen, "Ouch!", (center, 90), 48)
        best = "New best!" if self.record else f"Best {self.best}"
        self._label(screen, f"Score {self.board.score}", (center, 152), 32)
        self._label(screen, best, (center, 192), 24)
        draw_hints(screen, OVER, (center, 250), font=self.font, size=24, outline=INK)

    def _label(self, screen: pygame.Surface, message: str, pos: tuple[int, int], size: int) -> None:
        text.draw(screen, message, pos, size=size, color=PAPER, anchor="midtop", font=self.font,
                  outline=INK)  # fmt: skip


def _center(cell: Cell) -> tuple[float, float]:
    return cell[0] * CELL + CELL / 2, cell[1] * CELL + CELL / 2


def _touching(a: Cell, b: Cell) -> bool:
    """Neighbours on the screen, not across its joined edges."""
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1


def _round(point: tuple[float, float]) -> tuple[int, int]:
    return round(point[0]), round(point[1])


GAME = Snake
