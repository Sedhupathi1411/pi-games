"""The one class every game (and the menu) extends."""

from collections.abc import Mapping
from typing import TYPE_CHECKING, ClassVar

import pygame

from pigames.engine.controls import Controls

if TYPE_CHECKING:
    from pigames.engine.app import App


class Game:
    """Subclass, declare `title` and `controls`, then override any of the hooks.

    class Pong(Game):
        title = "Pong"
        controls = {"up": "w", "down": "s"}

        def update(self, dt):
            if self.input.held("up"): ...

        def draw(self, screen):
            ...
    """

    title: ClassVar[str]
    controls: ClassVar[Mapping[str, str]]  # trigger name -> letter

    def __init__(self, app: "App") -> None:
        self.app = app
        self.input = Controls(self.controls)
        self.setup()

    def setup(self) -> None:
        """Called once when the game opens. Build your initial state here."""

    def update(self, dt: float) -> None:
        """Advance the game by `dt` seconds. Read input via `self.input`."""

    def draw(self, screen: pygame.Surface) -> None:
        """Render the current state. `screen` is config.WIDTH x config.HEIGHT."""
