"""A phone as the controller, when the console runs under Pi TV (github: rpi-setup).

Pi TV starts a game with PITV_SOCKET set to a Unix socket. Each line it sends is JSON:

    {"button": "a", "down": true}    up, down, left, right, a, b, x or y
    {"aim": [3.5, -1]}               a thumb was dragged this far: right, down
    {"pause": true}                  the phone shows its pause menu
    {"speaker": true}                a speaker is connected to the Pi: play sounds there
    {"game": "snake"}                open this game, or null to close the current one

It hears from us, each time with the "game" it is about:

    {"ended": true, "error": false}                             the game closed on its own
    {"directions": ["left", "right"], "buttons": {"a": "Jump"}} what works now; hide the rest
    {"effect": "coin", "buzz": [20, 40, 20]}                    play this sound (or ""), vibrate

Buttons become the same key events a keyboard makes, so games don't know the difference.
"""

import json
import logging
import os
import socket
from typing import Any

import pygame

log = logging.getLogger(__name__)

# Phone button -> the letter games agree on (see "Controls" in README.md).
KEYS = {
    "up": pygame.K_w,
    "down": pygame.K_s,
    "left": pygame.K_a,
    "right": pygame.K_d,
    "a": pygame.K_j,
    "b": pygame.K_k,
    "x": pygame.K_u,
    "y": pygame.K_i,
}

AIM = pygame.event.custom_type()  # with .x, .y: phone pixels, right and down
CHOOSE = pygame.event.custom_type()  # with .game: str | None


class Remote:
    def __init__(self, connection: socket.socket) -> None:
        connection.setblocking(False)
        self.paused = False
        self.speaker = False
        self._connection = connection
        self._partial = b""

    @classmethod
    def from_environment(cls) -> "Remote | None":
        """The phone's connection, or None when not started by Pi TV."""
        path = os.environ.get("PITV_SOCKET")
        if not path:
            return None
        connection = socket.socket(socket.AF_UNIX)
        connection.connect(path)
        return cls(connection)

    def events(self) -> list[pygame.event.Event]:
        """What happened since the last call."""
        events: list[pygame.event.Event] = []
        for line in self._lines():
            try:
                message = json.loads(line)
                if "pause" in message:
                    self.paused = bool(message["pause"])
                elif "speaker" in message:
                    self.speaker = bool(message["speaker"])
                elif "game" in message:
                    self.paused = False
                    events.append(pygame.event.Event(CHOOSE, game=message["game"]))
                elif "aim" in message:
                    x, y = message["aim"]
                    events.append(pygame.event.Event(AIM, x=float(x), y=float(y)))
                elif message.get("button") in KEYS:
                    kind = pygame.KEYDOWN if message["down"] else pygame.KEYUP
                    events.append(pygame.event.Event(kind, key=KEYS[message["button"]]))
            except (ValueError, KeyError, TypeError, AttributeError):
                log.warning("ignored from the phone: %r", line[:100])
        return events

    def tell(self, game: str, **facts: Any) -> None:
        try:
            self._connection.send(json.dumps({"game": game} | facts).encode() + b"\n")
        except OSError as problem:
            log.warning("couldn't tell the phone: %s", problem)

    def _lines(self) -> list[bytes]:
        try:
            while data := self._connection.recv(4096):
                self._partial += data
        except BlockingIOError:
            pass
        except OSError as error:
            log.warning("lost the phone connection: %s", error)
        *lines, self._partial = self._partial.split(b"\n")
        return lines
