"""The home screen: pick a game, or check for updates."""

from concurrent.futures import Future, ThreadPoolExecutor

import pygame

from pigames import config, updater
from pigames.engine import Game, text
from pigames.games import discover

UPDATE_ITEM = "Check for updates"
ROW_HEIGHT = 34


class Menu(Game):
    title = "Pi Games"
    controls = {"up": "w", "down": "s", "select": "j"}

    def setup(self) -> None:
        self.games = discover()
        self.items = [game.title for game in self.games] + [UPDATE_ITEM]
        self.cursor = 0
        self.update_status = ""
        self.commits_behind = 0
        # git talks to the network: run it off the render thread so the UI never freezes
        self._worker = ThreadPoolExecutor(max_workers=1)
        self._job: Future[int] | Future[None] | None = None

    def update(self, dt: float) -> None:
        self._poll_update_job()
        if self.input.pressed("up"):
            self.cursor = (self.cursor - 1) % len(self.items)
        if self.input.pressed("down"):
            self.cursor = (self.cursor + 1) % len(self.items)
        if self.input.pressed("select"):
            self._select()

    def draw(self, screen: pygame.Surface) -> None:
        center_x = config.WIDTH // 2
        text.draw(screen, self.title, (center_x, 30), size=56, anchor="midtop")
        for row, item in enumerate(self.items):
            selected = row == self.cursor
            label = f"> {item} <" if selected else item
            color = text.WHITE if selected else text.GREY
            y = 110 + row * ROW_HEIGHT
            text.draw(screen, label, (center_x, y), color=color, anchor="midtop")
        status_pos = (center_x, config.HEIGHT - 30)
        text.draw(screen, self.update_status, status_pos, size=20, color=text.GREY, anchor="midtop")

    def _select(self) -> None:
        if self.cursor < len(self.games):
            self.app.open(self.games[self.cursor])
        elif self._job is None:
            self._start_update_step()

    # --- updates: check first, a second press installs ----------------------

    def _start_update_step(self) -> None:
        if self.commits_behind:
            self.update_status = "Installing update..."
            self._job = self._worker.submit(updater.apply)
        else:
            self.update_status = "Checking for updates..."
            self._job = self._worker.submit(updater.commits_behind)

    def _poll_update_job(self) -> None:
        if self._job is None or not self._job.done():
            return
        job, self._job = self._job, None
        try:
            result = job.result()
        except updater.UpdateError as error:
            self.update_status = f"Update failed: {error}"
            return
        if result is None:  # apply() finished; the supervisor restarts us on the new code
            self.app.quit()
        elif result == 0:
            self.update_status = "Up to date"
        else:
            self.commits_behind = result
            self.update_status = f"{result} new change(s). Select again to install."
