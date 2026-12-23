"""The main loop: owns the display, routes input, and keeps a stack of open games.

The menu sits at the bottom of the stack; opening a game pushes it, holding
the exit key pops it. A game that crashes is logged and closed instead of
taking the whole console down.
"""

import logging
from collections.abc import Mapping, Sequence
from typing import NamedTuple

import pygame

from pigames import config
from pigames.engine import text
from pigames.engine.controls import Controls
from pigames.engine.game import Game
from pigames.engine.pad import Pad
from pigames.engine.remote import AIM, CHOOSE, Remote
from pigames.engine.speaker import Speaker

log = logging.getLogger(__name__)

BACKGROUND = (0, 0, 0)


class _Open(NamedTuple):
    game: Game
    view: pygame.Surface  # the part of the screen this game draws on


class App:
    def __init__(self, *, fullscreen: bool) -> None:
        pygame.init()
        flags = pygame.SCALED | (pygame.FULLSCREEN if fullscreen else 0)
        self.screen = pygame.display.set_mode((config.WIDTH, config.HEIGHT), flags, vsync=1)
        pygame.display.set_caption("Pi Games")
        pygame.mouse.set_visible(False)
        self.clock = pygame.Clock()
        self.exit_code: int | None = None
        self._stack: list[_Open] = []
        self._system = Controls({"exit": config.EXIT_KEY})
        self._remote = Remote.from_environment()
        self._speaker = Speaker()
        self._pad: Pad | None = None  # what the phone was last told
        self._dim = pygame.Surface(self.screen.get_size()).convert()
        self._dim.set_alpha(150)
        self.games: Mapping[str, type[Game]] = {}  # what a phone can choose from

    @property
    def has_phone(self) -> bool:
        return self._remote is not None

    @property
    def current(self) -> Game:
        return self._stack[-1].game

    def open(self, game: type[Game]) -> None:
        if config.EXIT_KEY in game.controls.values():
            raise ValueError(f"{game.__name__} binds {config.EXIT_KEY!r}, reserved for exit")
        self._stack.append(_Open(game(self), self._view(game.size)))
        self._speaker.load(game.folder() / "assets" / "sounds")

    def close(self, *, error: bool = False) -> None:
        closed = self._stack.pop().game
        if self._remote and len(self._stack) == 1:
            self._remote.tell(closed.key(), ended=True, error=error)
        self._system.reset()
        if self._stack:
            self.current.input.reset()  # it missed every key event while covered
        else:
            self.quit()

    def choose(self, name: str | None) -> None:
        """The phone picked another game, or none. Everything above the lobby closes."""
        del self._stack[1:]
        self._pad = None
        self._system.reset()
        if name is None:
            return
        try:
            self.open(self.games[name])
        except Exception:
            log.exception("can't open %r", name)
            if self._remote:
                self._remote.tell(name, ended=True, error=True)

    def effect(self, name: str, buzz: Sequence[int]) -> None:
        """Sound from the speaker if there is one, else from the phone, which also vibrates."""
        on_phone = "" if self._speaker.play(name) else name
        if self._remote and (on_phone or buzz):
            self._remote.tell(self.current.key(), effect=on_phone, buzz=list(buzz))

    def _show_pad(self, game: Game) -> None:
        pad = game.pad()
        if self._remote and pad is not None and pad != self._pad:
            self._pad = pad
            self._remote.tell(game.key(), **pad.message())

    def quit(self, code: int = 0) -> None:
        self.exit_code = code

    def run(self, first: type[Game]) -> int:
        self.open(first)
        while self.exit_code is None:
            dt = self.clock.tick(config.FPS) / 1000
            self.tick(dt)
        pygame.quit()
        return self.exit_code

    def _view(self, size: tuple[int, int]) -> pygame.Surface:
        width, height = size
        if not (0 < width <= config.WIDTH and 0 < height <= config.HEIGHT):
            raise ValueError(f"game size {size} must fit in {config.WIDTH}x{config.HEIGHT}")
        rect = pygame.Rect(0, 0, width, height)
        rect.center = self.screen.get_rect().center
        return self.screen.subsurface(rect)

    def tick(self, dt: float) -> None:
        """Run one frame: input, update, draw. `run` calls it in a loop; tests call it directly."""
        game, view = self._stack[-1]
        game.input.new_frame(dt)
        self._system.new_frame(dt)
        phone = self._remote.events() if self._remote else []
        if self._remote and self._remote.speaker != self._speaker.wanted:
            self._speaker.turn(self._remote.speaker)
        for event in phone + pygame.event.get():
            if event.type == pygame.QUIT:
                self.quit()
            if event.type == CHOOSE:
                self.choose(event.game)
                game, view = self._stack[-1]
            if event.type == AIM:
                game.input.drag(event.x, event.y)
            game.input.handle(event)
            self._system.handle(event)

        if len(self._stack) > 1 and self._system.held_for("exit") >= config.EXIT_HOLD_SECONDS:
            self.close()
            return

        paused = self._remote is not None and self._remote.paused
        try:
            if not paused:
                game.update(dt)
                self._show_pad(game)
            self.screen.fill(BACKGROUND)
            game.draw(view)
        except Exception:
            if len(self._stack) == 1:
                raise  # the menu itself is broken; let systemd restart us
            log.exception("%s crashed; returning to menu", game.title)
            self.close(error=True)
            return
        if paused:
            self._draw_paused()
        pygame.display.flip()

    def _draw_paused(self) -> None:
        self.screen.blit(self._dim, (0, 0))
        x, y = self.screen.get_rect().center
        text.draw(self.screen, "Paused", (x, y - 16), size=48, anchor="center")
        text.draw(self.screen, "Resume, restart or quit on your phone", (x, y + 24), size=20,
                  anchor="center")  # fmt: skip
