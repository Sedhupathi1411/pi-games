"""Rules every game must follow, checked automatically for each discovered game."""

import sys
from collections.abc import Iterator
from types import ModuleType

import pygame
import pytest

from pigames.engine import Game
from pigames.games import discover

# Things that hold pixel/font data outside Python's view of memory.
ASSET_TYPES = (pygame.Surface, pygame.font.Font)


def module_level_assets(module: ModuleType) -> list[str]:
    """Paths of assets reachable from a module's globals (including its classes).

    Assets created at import time live for as long as the console runs, even if the
    game is never played, so memory would grow with every game installed.
    """
    seen: set[int] = set()

    def walk(value: object, path: str) -> Iterator[str]:
        if id(value) in seen or isinstance(value, ModuleType):
            return
        seen.add(id(value))
        if isinstance(value, ASSET_TYPES):
            yield path
        elif isinstance(value, dict):
            for key, item in value.items():
                yield from walk(item, f"{path}[{key!r}]")
        elif isinstance(value, list | tuple | set | frozenset):
            for index, item in enumerate(value):
                yield from walk(item, f"{path}[{index}]")
        elif isinstance(value, type) and value.__module__ == module.__name__:
            for name, attr in vars(value).items():
                yield from walk(attr, f"{path}.{name}")

    return [path for name, value in vars(module).items() for path in walk(value, name)]


@pytest.mark.parametrize("game", discover(), ids=lambda game: game.title)
def test_game_loads_no_assets_at_import(game: type[Game]) -> None:
    offenders = module_level_assets(sys.modules[game.__module__])
    assert not offenders, f"load these in setup() and keep them on self instead: {offenders}"


def test_asset_check_catches_module_level_assets() -> None:
    module = ModuleType("fake_game")
    module.SPRITES = {"player": [pygame.Surface((1, 1))]}  # type: ignore[attr-defined]

    class Fake(Game):
        background = pygame.Surface((1, 1))

    Fake.__module__ = module.__name__
    module.Fake = Fake  # type: ignore[attr-defined]

    assert module_level_assets(module) == ["SPRITES['player'][0]", "Fake.background"]
