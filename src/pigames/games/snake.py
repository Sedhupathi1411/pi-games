"""Snake: eat food, grow, don't bite yourself. Walls wrap around."""

import random
from collections import deque
from dataclasses import dataclass, field

import pygame

from pigames import config
from pigames.engine import Game, text

CELL = 20
COLS, ROWS = config.WIDTH // CELL, config.HEIGHT // CELL
STEP_SECONDS = 0.12

Cell = tuple[int, int]
DIRECTIONS: dict[str, Cell] = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}


@dataclass
class Board:
    """Pure game rules, no pygame: easy to unit test."""

    rng: random.Random = field(default_factory=random.Random)
    body: deque[Cell] = field(default_factory=lambda: deque([(COLS // 2, ROWS // 2)]))
    direction: Cell = (1, 0)
    queued: Cell = (1, 0)
    score: int = 0
    alive: bool = True
    food: Cell = (0, 0)

    def __post_init__(self) -> None:
        self.food = self._random_free_cell()

    def turn(self, direction: Cell) -> None:
        reverse = (-self.direction[0], -self.direction[1])
        if direction != reverse:  # can't fold back into yourself
            self.queued = direction

    def step(self) -> None:
        if not self.alive:
            return
        self.direction = self.queued
        x, y = self.body[0]
        head = ((x + self.direction[0]) % COLS, (y + self.direction[1]) % ROWS)
        eating = head == self.food
        if not eating:
            self.body.pop()  # move the tail first so chasing it is legal
        if head in self.body:
            self.alive = False
            return
        self.body.appendleft(head)
        if eating:
            self.score += 1
            self.food = self._random_free_cell()

    def _random_free_cell(self) -> Cell:
        free = [(x, y) for x in range(COLS) for y in range(ROWS) if (x, y) not in self.body]
        return self.rng.choice(free)


class Snake(Game):
    title = "Snake"
    controls = {"up": "w", "down": "s", "left": "a", "right": "d", "restart": "j"}

    def setup(self) -> None:
        self.board = Board()
        self.timer = 0.0

    def update(self, dt: float) -> None:
        if not self.board.alive:
            if self.input.pressed("restart"):
                self.setup()
            return
        for name, direction in DIRECTIONS.items():
            if self.input.pressed(name):
                self.board.turn(direction)
        self.timer += dt
        while self.timer >= STEP_SECONDS:
            self.timer -= STEP_SECONDS
            self.board.step()

    def draw(self, screen: pygame.Surface) -> None:
        fx, fy = self.board.food
        pygame.draw.rect(screen, (220, 60, 60), (fx * CELL, fy * CELL, CELL, CELL))
        for x, y in self.board.body:
            pygame.draw.rect(
                screen, (80, 200, 120), (x * CELL + 1, y * CELL + 1, CELL - 2, CELL - 2)
            )
        text.draw(screen, f"Score {self.board.score}", (8, 6), size=22)
        if not self.board.alive:
            center = (config.WIDTH // 2, config.HEIGHT // 2)
            text.draw(screen, "Game over", center, size=48, anchor="center")
            text.draw(screen, "J to restart", (center[0], center[1] + 40), anchor="center")


GAME = Snake
