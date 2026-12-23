"""Key manager: games name their triggers and bind each one to a letter a-z.

On the dev machine the letters come from the keyboard. On the Pi, GPIO buttons
are turned into the same key events by the kernel (the `gpio-key` overlay),
so games never know the difference.
"""

import string
from collections.abc import Mapping

import pygame

LETTERS = frozenset(string.ascii_lowercase)


class Controls:
    """Tracks the state of named triggers, e.g. Controls({"jump": "w"})."""

    def __init__(self, bindings: Mapping[str, str]) -> None:
        validate_bindings(bindings)
        self._names = frozenset(bindings)
        self._by_key = {getattr(pygame, f"K_{key}"): name for name, key in bindings.items()}
        self._pressed: set[str] = set()
        self._released: set[str] = set()
        self._held_for: dict[str, float] = {}
        self.dragged = (0.0, 0.0)  # how far the phone's thumb moved this frame: right, down

    # --- queried by games -------------------------------------------------

    def pressed(self, name: str) -> bool:
        """True only on the frame the trigger went down."""
        return self._check(name) in self._pressed

    def released(self, name: str) -> bool:
        """True only on the frame the trigger went up."""
        return self._check(name) in self._released

    def held(self, name: str) -> bool:
        """True for as long as the trigger is down."""
        return self._check(name) in self._held_for

    def held_for(self, name: str) -> float:
        """Seconds the trigger has been held, 0 if it is up."""
        return self._held_for.get(self._check(name), 0.0)

    # --- driven by the app loop -------------------------------------------

    def new_frame(self, dt: float) -> None:
        self._pressed.clear()
        self._released.clear()
        self.dragged = (0.0, 0.0)
        for name in self._held_for:
            self._held_for[name] += dt

    def reset(self) -> None:
        """Forget all state, e.g. when control returns from another game."""
        self._pressed.clear()
        self._released.clear()
        self._held_for.clear()

    def handle(self, event: pygame.event.Event) -> None:
        name = self._by_key.get(getattr(event, "key", None))
        if name is None:
            return
        if event.type == pygame.KEYDOWN and name not in self._held_for:
            self._pressed.add(name)
            self._held_for[name] = 0.0
        elif event.type == pygame.KEYUP and name in self._held_for:
            self._released.add(name)
            del self._held_for[name]

    def drag(self, x: float, y: float) -> None:
        self.dragged = (self.dragged[0] + x, self.dragged[1] + y)

    def _check(self, name: str) -> str:
        if name not in self._names:
            raise KeyError(f"unknown trigger {name!r}; declared: {sorted(self._names)}")
        return name


def validate_bindings(bindings: Mapping[str, str]) -> None:
    """Fail fast on typos: keys must be single letters and not shared between triggers."""
    seen: dict[str, str] = {}
    for name, key in bindings.items():
        if key not in LETTERS:
            raise ValueError(f"trigger {name!r} is bound to {key!r}; use a single letter a-z")
        if key in seen:
            raise ValueError(f"triggers {seen[key]!r} and {name!r} are both bound to {key!r}")
        seen[key] = name
