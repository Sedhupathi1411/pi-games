"""The main loop: owns the display, routes input, and keeps a stack of open games.

The menu sits at the bottom of the stack; opening a game pushes it, holding
the exit key pops it. A game that crashes is logged and closed instead of
taking the whole console down.
"""

import logging

import pygame

from pigames import config
from pigames.engine.controls import Controls
from pigames.engine.game import Game

log = logging.getLogger(__name__)

BACKGROUND = (0, 0, 0)


class App:
    def __init__(self, *, fullscreen: bool) -> None:
        pygame.init()
        flags = pygame.SCALED | (pygame.FULLSCREEN if fullscreen else 0)
        self.screen = pygame.display.set_mode((config.WIDTH, config.HEIGHT), flags, vsync=1)
        pygame.display.set_caption("Pi Games")
        pygame.mouse.set_visible(False)
        self.clock = pygame.Clock()
        self.exit_code: int | None = None
        self._stack: list[Game] = []
        self._system = Controls({"exit": config.EXIT_KEY})

    def open(self, game: type[Game]) -> None:
        if config.EXIT_KEY in game.controls.values():
            raise ValueError(f"{game.__name__} binds {config.EXIT_KEY!r}, reserved for exit")
        self._stack.append(game(self))

    def close(self) -> None:
        self._stack.pop()
        self._system.reset()
        if self._stack:
            self._stack[-1].input.reset()  # it missed every key event while covered
        else:
            self.quit()

    def quit(self, code: int = 0) -> None:
        self.exit_code = code

    def run(self, first: type[Game]) -> int:
        self.open(first)
        while self.exit_code is None:
            dt = self.clock.tick(config.FPS) / 1000
            self._frame(dt)
        pygame.quit()
        return self.exit_code

    def _frame(self, dt: float) -> None:
        game = self._stack[-1]
        game.input.new_frame(dt)
        self._system.new_frame(dt)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.quit()
            game.input.handle(event)
            self._system.handle(event)

        if len(self._stack) > 1 and self._system.held_for("exit") >= config.EXIT_HOLD_SECONDS:
            self.close()
            return

        try:
            game.update(dt)
            self.screen.fill(BACKGROUND)
            game.draw(self.screen)
        except Exception:
            if len(self._stack) == 1:
                raise  # the menu itself is broken; let systemd restart us
            log.exception("%s crashed; returning to menu", game.title)
            self.close()
            return
        pygame.display.flip()
