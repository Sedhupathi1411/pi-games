"""The one class every game (and the menu) extends."""

from collections.abc import Mapping
from functools import cached_property
from typing import TYPE_CHECKING, ClassVar

import pygame

from pigames import config
from pigames.engine.controls import Controls
from pigames.engine.storage import Storage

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
    # The area the game draws on, centred on the 640x360 screen with black borders.
    # Prefer the full screen; use e.g. (360, 360) or (202, 360) only if the game needs it.
    size: ClassVar[tuple[int, int]] = (config.WIDTH, config.HEIGHT)

    def __init__(self, app: "App") -> None:
        self.app = app
        self.input = Controls(self.controls)
        self.setup()

    @classmethod
    def key(cls) -> str:
        """Stable id: the game's module/package name, e.g. "snake"."""
        return cls.__module__.removeprefix("pigames.games.").split(".")[0]

    @cached_property
    def storage(self) -> Storage:
        """Settings and high scores that survive reboots."""
        return Storage(self.key())

    def setup(self) -> None:
        """Called once when the game opens. Build your initial state here."""

    def update(self, dt: float) -> None:
        """Advance the game by `dt` seconds. Read input via `self.input`."""

    def draw(self, screen: pygame.Surface) -> None:
        """Render the current state. `screen` is exactly `size` pixels."""
