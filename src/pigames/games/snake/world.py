"""Snake's rules: pure Python, no pygame, so every rule is unit-testable."""

import random
from collections import deque
from dataclasses import dataclass, field

from pigames import config

CELL = 20
COLS, ROWS = config.WIDTH // CELL, config.HEIGHT // CELL
START_LENGTH = 4
STEP_SLOWEST, STEP_FASTEST = 0.15, 0.075  # seconds per cell
STEP_GAIN = 0.002  # quicker by this much for each cell of length
GOLD_EVERY, GOLD_POINTS = 5, 3

Cell = tuple[int, int]
DIRECTIONS: dict[str, Cell] = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}


def start_body() -> deque[Cell]:
    return deque((COLS // 2 - i, ROWS // 2) for i in range(START_LENGTH))


@dataclass
class Board:
    rng: random.Random = field(default_factory=random.Random)
    body: deque[Cell] = field(default_factory=start_body)
    direction: Cell = (1, 0)
    turns: deque[Cell] = field(default_factory=deque)  # asked for, one per step
    score: int = 0
    eaten: int = 0
    alive: bool = True
    food: Cell = (0, 0)
    old_tail: Cell | None = None  # the cell it left in the last step; None if it grew
    events: list[str] = field(default_factory=list)  # eat, gold, crash: in the last step

    def __post_init__(self) -> None:
        self.food = self._random_free_cell()

    @property
    def golden(self) -> bool:
        return self.eaten % GOLD_EVERY == GOLD_EVERY - 1

    @property
    def step_seconds(self) -> float:
        return max(STEP_FASTEST, STEP_SLOWEST - STEP_GAIN * (len(self.body) - START_LENGTH))

    def begin(self, direction: Cell) -> None:
        """The first move, which may go any way."""
        if direction == (-self.direction[0], -self.direction[1]):
            self.body.reverse()
        self.direction = direction

    def turn(self, direction: Cell) -> None:
        """Remembers two turns, so that a quick U-turn works."""
        last = self.turns[-1] if self.turns else self.direction
        sideways = direction[0] * last[0] + direction[1] * last[1] == 0
        if sideways and len(self.turns) < 2:
            self.turns.append(direction)

    def step(self) -> None:
        self.events.clear()
        if not self.alive:
            return
        if self.turns:
            self.direction = self.turns.popleft()
        x, y = self.body[0]
        head = ((x + self.direction[0]) % COLS, (y + self.direction[1]) % ROWS)
        eating = head == self.food
        # Move the tail first, so that chasing it is legal.
        self.old_tail = None if eating else self.body.pop()
        if head in self.body:
            self.alive = False
            self.events.append("crash")
            return
        self.body.appendleft(head)
        if eating:
            self.events.append("gold" if self.golden else "eat")
            self.score += GOLD_POINTS if self.golden else 1
            self.eaten += 1
            self.food = self._random_free_cell()

    def _random_free_cell(self) -> Cell:
        free = [(x, y) for x in range(COLS) for y in range(ROWS) if (x, y) not in self.body]
        return self.rng.choice(free)
