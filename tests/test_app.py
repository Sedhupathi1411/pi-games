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
    app.tick(0.016)
    assert isinstance(app.current, Menu)
    assert app.exit_code is None


def test_holding_exit_key_returns_to_menu(app: App) -> None:
    app.open(Menu)
    app.open(Idle)
    pygame.event.post(key(config.EXIT_KEY, down=True))
    app.tick(0.0)
    app.tick(config.EXIT_HOLD_SECONDS)
    assert isinstance(app.current, Menu)


@pytest.mark.parametrize("game", discover(), ids=lambda game: game.title)
def test_every_game_runs_a_few_frames(app: App, game: type[Game]) -> None:
    app.open(Menu)
    app.open(game)  # also validates its controls and the reserved exit key
    for _ in range(10):
        app.tick(0.1)
    assert type(app.current) is game


class Portrait(Game):
    title = "Portrait"
    controls = {"go": "j"}
    size = (200, 360)

    def draw(self, screen: pygame.Surface) -> None:
        self.drawn_size = screen.get_size()
        screen.fill((255, 255, 255))


def test_smaller_games_are_centred_with_borders(app: App) -> None:
    app.open(Portrait)
    app.tick(0.0)
    assert app.current.drawn_size == (200, 360)  # type: ignore[attr-defined]
    assert tuple(app.screen.get_at((0, 0))) == (0, 0, 0, 255)  # border
    assert tuple(app.screen.get_at((config.WIDTH // 2, 10))) == (255, 255, 255, 255)  # game area


def test_oversized_game_is_rejected(app: App) -> None:
    class Huge(Idle):
        size = (config.WIDTH + 1, config.HEIGHT)

    with pytest.raises(ValueError, match="must fit"):
        app.open(Huge)
