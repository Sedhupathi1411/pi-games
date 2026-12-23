"""The one class every game (and the menu) extends."""

import sys
from collections.abc import Mapping
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

import pygame

from pigames import config
from pigames.engine.controls import Controls
from pigames.engine.pad import Pad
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

    # What `effect` makes the phone do besides playing the sound of that name: milliseconds of
    # vibration, pause, vibration... Keep it for things that matter; buttons already tick.
    buzzes: ClassVar[Mapping[str, tuple[int, ...]]] = {}

    def __init__(self, app: "App") -> None:
        self.app = app
        self.input = Controls(self.controls)
        self.setup()

    @classmethod
    def key(cls) -> str:
        """Stable id: the game's module/package name, e.g. "snake"."""
        return cls.__module__.removeprefix("pigames.games.").split(".")[0]

    @classmethod
    def folder(cls) -> Path:
        return Path(sys.modules[cls.__module__].__file__ or "").parent

    @cached_property
    def storage(self) -> Storage:
        """Settings and high scores that survive reboots."""
        return Storage(self.key())

    def effect(self, name: str) -> None:
        """Plays assets/sounds/<name>.wav and vibrates `buzzes[name]`, whichever exist."""
        self.app.effect(name, self.buzzes.get(name, ()))

    def pad(self) -> Pad | None:
        """The controls that work right now; the phone shows only those. Asked every frame, so
        return ready-made ones. None keeps what pitv.toml says."""
        return None

    def setup(self) -> None:
        """Called once when the game opens. Build your initial state here."""

    def update(self, dt: float) -> None:
        """Advance the game by `dt` seconds. Read input via `self.input`."""

    def draw(self, screen: pygame.Surface) -> None:
        """Render the current state. `screen` is exactly `size` pixels."""
