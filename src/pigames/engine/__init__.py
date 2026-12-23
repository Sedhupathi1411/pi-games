"""Everything a game needs: `from pigames.engine import Game, text`."""

from pigames.engine import text
from pigames.engine.game import Game
from pigames.engine.pad import Pad

__all__ = ["Game", "Pad", "text"]
