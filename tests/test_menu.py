import subprocess
from collections.abc import Iterator

import pygame
import pytest

from pigames import power
from pigames.engine.app import App
from pigames.engine.storage import Storage, default_root
from pigames.menu import Menu
from pigames.menu.settings import POWER_OFF, RESET, Settings
from tests.helpers import key


@pytest.fixture
def app() -> Iterator[App]:
    app = App(fullscreen=False)
    app.open(Menu)
    yield app
    pygame.quit()


def press(app: App, letter: str) -> None:
    pygame.event.post(key(letter, down=True))
    app.tick(0.016)
    pygame.event.post(key(letter, down=False))
    app.tick(0.016)


def status(app: App) -> str:
    screen = app.current
    assert isinstance(screen, Menu | Settings)
    return screen.status


def choose(app: App, item: str) -> None:
    screen = app.current
    assert isinstance(screen, Menu | Settings)
    while screen.items[screen.cursor] != item:
        press(app, "s")
    press(app, "j")


def test_settings_opens_from_the_menu_and_back_returns(app: App) -> None:
    choose(app, Settings.title)
    assert isinstance(app.current, Settings)
    choose(app, "Back")
    assert isinstance(app.current, Menu)


def test_reset_needs_a_second_press_then_wipes_saved_data(app: App) -> None:
    Storage("snake").set("best", 12)
    choose(app, Settings.title)
    choose(app, RESET)
    assert "again" in status(app)
    assert Storage("snake").get("best", 0) == 12
    press(app, "j")
    assert Storage("snake").get("best", 0) == 0
    assert not list(default_root().glob("*.json"))


def test_moving_away_disarms_the_confirmation(app: App) -> None:
    Storage("snake").set("best", 12)
    choose(app, Settings.title)
    choose(app, RESET)
    press(app, "s")
    press(app, "w")
    press(app, "j")  # first press again, not a confirmation
    assert Storage("snake").get("best", 0) == 12


def test_power_off_does_nothing_off_the_pi(app: App) -> None:
    choose(app, Settings.title)
    choose(app, POWER_OFF)
    press(app, "j")
    assert status(app) == "Can't power off: only on the Pi"


def test_power_runs_systemctl_through_sudo_on_the_pi(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    monkeypatch.setenv("SDL_VIDEODRIVER", "kmsdrm")
    monkeypatch.setattr(subprocess, "run", lambda cmd, **_: calls.append(cmd))
    power.reboot()
    assert calls == [["sudo", "-n", "systemctl", "reboot"]]
