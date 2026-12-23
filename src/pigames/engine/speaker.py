"""Plays sound effects on the speaker or earbuds connected to the Pi, when there are any.

Opening one takes up to a second, so a thread does that and the game never waits. The mixing
itself happens in a thread of SDL's. Until a speaker is open, `play` says no, and the phone plays
the sound instead.
"""

import logging
import threading
from pathlib import Path

import pygame

log = logging.getLogger(__name__)

RATE = 48000  # what Bluetooth speakers use here; another rate makes them start slower
BUFFER = 1024  # samples, about 20 ms; less stutters on the Pi
TRIES = 10  # a speaker that just connected needs a few seconds


class Speaker:
    def __init__(self) -> None:
        self.wanted = False
        self._folder: Path | None = None
        self._sounds: dict[str, pygame.mixer.Sound] = {}
        self._changed = threading.Event()
        self._thread: threading.Thread | None = None

    def turn(self, on: bool) -> None:
        self.wanted = on
        if on and self._thread is None:
            self._thread = threading.Thread(target=self._work, daemon=True)
            self._thread.start()
        self._changed.set()

    def load(self, folder: Path) -> None:
        """Use the sounds in this folder from now on."""
        self._folder = folder
        self._changed.set()

    def play(self, name: str) -> bool:
        sound = self._sounds.get(name)
        if sound is None or not self.wanted:
            return False
        try:
            sound.play()
        except pygame.error:  # just closed
            return False
        return True

    def _work(self) -> None:
        """Makes things the way `turn` and `load` last asked."""
        opened, loaded = False, None
        while True:
            self._changed.wait()
            self._changed.clear()
            if self.wanted and not opened:
                opened = self._open()
            elif opened and not self.wanted:
                self._sounds, loaded, opened = {}, None, False
                pygame.mixer.quit()
            if opened and self._folder != loaded:
                loaded = self._folder
                files = loaded.glob("*.wav") if loaded else ()
                self._sounds = {file.stem: pygame.mixer.Sound(file) for file in files}

    def _open(self) -> bool:
        for _ in range(TRIES):
            try:
                pygame.mixer.init(RATE, -16, 2, BUFFER)
                return True
            except pygame.error as error:
                log.info("speaker: %s", error)
            self._changed.wait(1)
            if not self.wanted:
                break
        return False
