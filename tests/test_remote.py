"""The phone controller: messages from Pi TV become ordinary key events."""

import json
import socket
import tomllib
from collections.abc import Iterator
from pathlib import Path

import pygame
import pytest

from pigames.engine.app import App
from pigames.engine.game import Game
from pigames.engine.remote import KEYS, Remote
from pigames.games import discover

Phone = tuple[socket.socket, Remote]


@pytest.fixture
def phone() -> Iterator[Phone]:
    ours, theirs = socket.socketpair()
    yield ours, Remote(theirs)
    ours.close()
    theirs.close()


def test_buttons_become_keys_even_when_cut_in_half(phone: Phone) -> None:
    ours, remote = phone
    text = json.dumps({"button": "a", "down": True}).encode() + b"\n"
    ours.send(text[:9])
    assert remote.events() == []
    ours.send(text[9:] + b'{"button": "left", "down": false}\n')
    events = [(event.type, event.key) for event in remote.events()]
    assert events == [(pygame.KEYDOWN, pygame.K_j), (pygame.KEYUP, pygame.K_a)]


def test_nonsense_and_a_closed_connection_are_harmless(phone: Phone) -> None:
    ours, remote = phone
    ours.send(b'nope\n[]\n{"button": "z", "down": true}\n{"button": "a"}\n')
    assert remote.events() == []
    ours.close()
    assert remote.events() == []


class Counter(Game):
    title = "Counter"
    controls = {"jump": "j"}

    def setup(self) -> None:
        self.updates = self.jumps = 0

    def update(self, dt: float) -> None:
        self.updates += 1
        self.jumps += self.input.pressed("jump")


def test_phone_plays_and_pauses_a_game(phone: Phone) -> None:
    ours, remote = phone
    app = App(fullscreen=False)
    app._remote = remote
    app.open(Counter)
    ours.send(b'{"button": "a", "down": true}\n')
    app.tick(0.01)
    ours.send(b'{"pause": true}\n')
    app.tick(0.01)
    app.tick(0.01)
    game = app.current
    assert isinstance(game, Counter)
    assert (game.jumps, game.updates) == (1, 1)


def test_manifest_covers_every_game_and_control() -> None:
    manifest = tomllib.loads((Path(__file__).parents[1] / "pitv.toml").read_text())
    games = {game.key(): game for game in discover()}
    assert set(manifest["games"]) == set(games)
    for key, entry in manifest["games"].items():
        offered = {"up", "down", "left", "right"} | set(entry["buttons"])
        letters = {pygame.key.name(KEYS[button]) for button in offered}
        assert set(games[key].controls.values()) <= letters, key
        assert entry["title"] == games[key].title
