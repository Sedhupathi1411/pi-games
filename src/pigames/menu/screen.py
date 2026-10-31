"""Look and navigation shared by the console's own screens: home and settings."""

import pygame

from pigames import config
from pigames.engine import Game, text
from pigames.engine.assets import Assets

assets = Assets(__file__)

TITLE_FONT = "PressStart2P.ttf"
TITLE_SIZE = 32  # the font is drawn on an 8px grid: keep multiples of 8
LIST_TOP = 100
ROW_HEIGHT = 30


class ListScreen(Game):
    """A title, a list to move through with up/down, and a status line.

    Subclasses fill `self.items` in `setup()` and handle `select(item)`.
    """

    controls = {"up": "w", "down": "s", "select": "j"}

    def setup(self) -> None:
        self.title_font = assets.path(TITLE_FONT)
        self.items: list[str] = []
        self.cursor = 0
        self.status = ""

    def select(self, item: str) -> None:
        """Called when `item` is chosen."""

    def moved(self) -> None:
        """Called when the cursor moves to another item."""

    def update(self, dt: float) -> None:
        step = int(self.input.pressed("down")) - int(self.input.pressed("up"))
        if step:
            self.cursor = (self.cursor + step) % len(self.items)
            self.moved()
        if self.input.pressed("select"):
            self.select(self.items[self.cursor])

    def draw(self, screen: pygame.Surface) -> None:
        center_x = config.WIDTH // 2
        text.draw(
            screen,
            self.title,
            (center_x, 36),
            size=TITLE_SIZE,
            font=self.title_font,
            anchor="midtop",
        )
        for row, item in enumerate(self.items):
            selected = row == self.cursor
            label = f"> {item} <" if selected else item
            color = text.WHITE if selected else text.GREY
            text.draw(
                screen, label, (center_x, LIST_TOP + row * ROW_HEIGHT), color=color, anchor="midtop"
            )
        status_pos = (center_x, config.HEIGHT - 30)
        text.draw(screen, self.status, status_pos, size=20, color=text.GREY, anchor="midtop")
