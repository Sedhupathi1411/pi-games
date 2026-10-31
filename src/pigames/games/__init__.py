"""Game registry.

To add a game, drop a module (or package) into this folder that defines
`GAME = YourGameClass`. That's the only rule; the menu picks it up.
"""

import importlib
import logging
import pkgutil

from pigames.engine import Game

log = logging.getLogger(__name__)


def discover() -> list[type[Game]]:
    """Every installed game, sorted by title. A game that fails to import is
    skipped (and logged) so one bad game can't brick the console."""
    games: list[type[Game]] = []
    for module_info in pkgutil.iter_modules(__path__):
        try:
            module = importlib.import_module(f"{__name__}.{module_info.name}")
            games.append(module.GAME)
        except Exception:
            log.exception("skipping game %r: failed to load", module_info.name)
    return sorted(games, key=lambda game: game.title)
