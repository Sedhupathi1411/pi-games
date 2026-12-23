"""The phone controller: messages from Pi TV become ordinary key events."""

import contextlib
import json
import socket
import time
import tomllib
from collections.abc import Iterator
from pathlib import Path

import pygame
import pytest

from pigames.engine.app import App
from pigames.engine.game import Game
from pigames.engine.pad import Pad
from pigames.engine.remote import KEYS, Remote
from pigames.games import discover
from pigames.games.latchkey import Latchkey
from pigames.lobby import Lobby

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


class Crashes(Counter):
    def update(self, dt: float) -> None:
        raise RuntimeError("boom")


class WontOpen(Counter):
    def setup(self) -> None:
        raise RuntimeError("boom")


def test_phone_switches_games_without_a_restart(phone: Phone) -> None:
    ours, remote = phone
    ours.settimeout(1)
    app = App(fullscreen=False)
    app._remote = remote
    app.games = {"counter": Counter, "crashes": Crashes, "wont_open": WontOpen}
    app.open(Lobby)
    app.open(Counter)

    def say(**message: object) -> Game:
        ours.send(json.dumps(message).encode() + b"\n")
        app.tick(0.01)
        return app.current

    before = app.current
    say(pause=True)
    after = say(game="counter")  # restart, which also ends the pause
    assert isinstance(after, Counter)
    assert after is not before
    assert after.updates == 1
    assert isinstance(say(game=None), Lobby)
    for name in ("crashes", "wont_open", "missing"):
        assert isinstance(say(game=name), Lobby)
        answer = json.loads(ours.recv(999))
        assert answer["error"] is True
    assert app.exit_code is None


class Tells(Counter):
    buzzes = {"hurt": (90,)}

    def pad(self) -> Pad:
        return Pad(a="Jump") if self.updates < 2 else Pad(left_right="Level", b="Back")

    def update(self, dt: float) -> None:
        super().update(dt)
        if self.updates == 1:
            self.effect("hurt")


def test_game_tells_the_phone_what_to_show_and_play(phone: Phone) -> None:
    ours, remote = phone
    app = App(fullscreen=False)
    app._remote = remote
    app.open(Lobby)
    app.open(Tells)
    for _ in range(4):
        app.tick(0.01)
    lines = [json.loads(line) for line in ours.recv(9999).splitlines()]
    assert [{k: v for k, v in line.items() if k != "game"} for line in lines] == [
        {"effect": "hurt", "buzz": [90]},
        {"directions": [], "buttons": {"a": "Jump"}},
        {"directions": ["left", "right"], "buttons": {"b": "Back"}},
    ]


def test_speaker_takes_over_from_the_phone(phone: Phone) -> None:
    ours, remote = phone
    ours.settimeout(0.05)
    app = App(fullscreen=False)
    app._remote = remote
    app.open(Lobby)
    app.open(Latchkey)

    def phone_plays(speaker: bool) -> bool:
        """What it settles on: opening a speaker takes a moment."""
        ours.send(json.dumps({"speaker": speaker}).encode() + b"\n")
        app.tick(0.01)
        time.sleep(0.5)
        with contextlib.suppress(TimeoutError):
            while ours.recv(9999):
                pass
        app.effect("coin", ())
        app.effect("hurt", (120,))
        lines = [json.loads(line) for line in ours.recv(9999).splitlines()]
        assert lines[-1]["buzz"] == [120]  # always on the phone
        assert len(lines) == (1 if speaker else 2)
        return bool(lines[-1]["effect"])

    assert phone_plays(speaker=False)
    assert not phone_plays(speaker=True)
    assert phone_plays(speaker=False)
    assert not phone_plays(speaker=True)
    app._speaker.turn(False)


def test_manifest_covers_every_game_and_control() -> None:
    root = Path(__file__).parents[1]
    manifest = tomllib.loads((root / "pitv.toml").read_text())
    games = {game.key(): game for game in discover()}
    assert set(manifest["games"]) == set(games)
    for key, entry in manifest["games"].items():
        letters = {pygame.key.name(key) for key in KEYS.values()}
        assert set(games[key].controls.values()) <= letters, key
        assert entry["title"] == games[key].title
        assert (root / manifest["images"].replace("{game}", key)).is_file()


def test_lobby_text_is_centred() -> None:
    app = App(fullscreen=False)
    app.open(Lobby)
    app.tick(0.01)
    drawn = pygame.mask.from_threshold(app.screen, (240, 240, 240), (60, 60, 60))
    boxes = drawn.get_bounding_rects()
    box = boxes[0].unionall(boxes[1:])
    x, y = app.screen.get_rect().center
    assert abs(box.centerx - x) <= 3
    assert abs(box.centery - y) <= 6
