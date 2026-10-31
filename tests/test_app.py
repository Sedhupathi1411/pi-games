from collections.abc import Iterator

import pygame
import pytest

from pigames import config
from pigames.engine import Game
from pigames.engine.app import App
from pigames.games import discover
from pigames.menu import Menu
from tests.helpers import key


@pytest.fixture
def app() -> Iterator[App]:
    yield App(fullscreen=False)
    pygame.quit()


class Idle(Game):
    title = "Idle"
    controls = {"go": "j"}


class Crashes(Game):
    title = "Crashes"
    controls = {"go": "j"}

    def update(self, dt: float) -> None:
        raise RuntimeError("boom")


def test_crashing_game_returns_to_menu(app: App) -> None:
    app.open(Menu)
    app.open(Crashes)
    app._frame(0.016)
    assert isinstance(app._stack[-1], Menu)
    assert app.exit_code is None


def test_holding_exit_key_returns_to_menu(app: App) -> None:
    app.open(Menu)
    app.open(Idle)
    pygame.event.post(key(config.EXIT_KEY, down=True))
    app._frame(0.0)
    app._frame(config.EXIT_HOLD_SECONDS)
    assert isinstance(app._stack[-1], Menu)


@pytest.mark.parametrize("game", discover(), ids=lambda game: game.title)
def test_every_game_runs_a_few_frames(app: App, game: type[Game]) -> None:
    app.open(Menu)
    app.open(game)  # also validates its controls and the reserved exit key
    for _ in range(10):
        app._frame(0.1)
    assert app._stack[-1].__class__ is game
