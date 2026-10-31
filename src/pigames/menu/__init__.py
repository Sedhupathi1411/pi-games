"""The home screen: pick a game, open settings, or check for updates."""

from concurrent.futures import Future, ThreadPoolExecutor

from pigames import updater
from pigames.games import discover
from pigames.menu.screen import ListScreen
from pigames.menu.settings import Settings

UPDATE_ITEM = "Check for updates"


class Menu(ListScreen):
    title = "Pi Games"

    def setup(self) -> None:
        super().setup()
        self.games = discover()
        self.items = [game.title for game in self.games] + [Settings.title, UPDATE_ITEM]
        self.commits_behind = 0
        # git talks to the network: run it off the render thread so the UI never freezes
        self._worker = ThreadPoolExecutor(max_workers=1)
        self._job: Future[int] | Future[None] | None = None

    def update(self, dt: float) -> None:
        self._poll_update_job()
        super().update(dt)

    def select(self, item: str) -> None:
        if self.cursor < len(self.games):
            self.app.open(self.games[self.cursor])
        elif item == Settings.title:
            self.app.open(Settings)
        elif self._job is None:
            self._start_update_step()

    # --- updates: check first, a second press installs ----------------------

    def _start_update_step(self) -> None:
        if self.commits_behind:
            self.status = "Installing update..."
            self._job = self._worker.submit(updater.apply)
        else:
            self.status = "Checking for updates..."
            self._job = self._worker.submit(updater.commits_behind)

    def _poll_update_job(self) -> None:
        if self._job is None or not self._job.done():
            return
        job, self._job = self._job, None
        try:
            result = job.result()
        except updater.UpdateError as error:
            self.status = f"Update failed: {error}"
            return
        if result is None:  # apply() finished; the supervisor restarts us on the new code
            self.app.quit()
        elif result == 0:
            self.status = "Up to date"
        else:
            self.commits_behind = result
            self.status = f"{result} new change(s). Select again to install."
