"""Console settings: power off, restart, wipe saved game data.

Anything that can't be undone asks for a second press on the same item first.
"""

from collections.abc import Callable

from pigames import power
from pigames.engine import storage
from pigames.menu.screen import ListScreen

POWER_OFF = "Power off"
RESTART = "Restart"
RESET = "Reset game data"
BACK = "Back"


class Settings(ListScreen):
    title = "Settings"

    def setup(self) -> None:
        super().setup()
        self.items = [POWER_OFF, RESTART, RESET, BACK]
        self.armed: str | None = None  # item waiting for its confirming second press
        self._actions: dict[str, tuple[str, Callable[[], None]]] = {
            POWER_OFF: ("power off", power.poweroff),
            RESTART: ("restart", power.reboot),
            RESET: ("erase all scores and settings", self._reset),
        }

    def moved(self) -> None:
        self.armed = None
        self.status = ""

    def select(self, item: str) -> None:
        if item == BACK:
            self.app.close()
            return
        verb, action = self._actions[item]
        if self.armed != item:
            self.armed = item
            self.status = f"Select again to {verb}"
            return
        self.armed = None
        try:
            action()
        except power.PowerError as error:
            self.status = f"Can't {verb}: {error}"

    def _reset(self) -> None:
        count = storage.clear_all()
        self.status = f"Game data reset ({count} file(s) removed)"
