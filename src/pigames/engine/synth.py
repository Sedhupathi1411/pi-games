"""Small sound effects made from a few numbers. `make assets` writes them as .wav files.

They play on the phone: Bluetooth sound from the Pi would slow the Wi-Fi the controller needs.
In a game's assets.toml:

    [[sound]]
    name = "coin"
    wave = "square"          # square, triangle or noise
    notes = [990, 1320]      # Hz, one after the other
    slide = false            # true: glide from note to note
    seconds = 0.18
    volume = 0.5             # 0 to 1
"""

import array
import math
import random
import sys
import tomllib
import wave
from pathlib import Path
from typing import Any

RATE = 22050
ATTACK = 0.003  # seconds; without it a sound starts with a click


def sound_files(game_dir: Path) -> dict[Path, dict[str, Any]]:
    manifest = tomllib.loads((game_dir / "assets.toml").read_text())
    folder = game_dir / "assets" / "sounds"
    return {folder / f"{sound['name']}.wav": sound for sound in manifest.get("sound", [])}


def write(path: Path, sound: dict[str, Any]) -> None:
    samples = array.array("h", (round(32767 * value) for value in render(sound)))
    if sys.byteorder == "big":
        samples.byteswap()
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(samples.tobytes())


def render(sound: dict[str, Any]) -> list[float]:
    """Samples from -1 to 1."""
    shape, notes = sound["wave"], [float(note) for note in sound["notes"]]
    if shape not in ("square", "triangle", "noise") or not notes:
        raise ValueError(f"bad sound {sound['name']!r}")
    count = round(sound["seconds"] * RATE)
    noise = random.Random(sound["name"])  # the same file every time
    level, phase, samples = 0.0, 0.0, []
    for i in range(count):
        before, phase = phase, phase + _note(notes, i / count, sound.get("slide", False)) / RATE
        if shape == "square":
            level = 0.6 if phase % 1 < 0.5 else -0.6  # it sounds louder than the others
        elif shape == "triangle":
            level = 4 * abs(phase % 1 - 0.5) - 1
        elif int(phase) != int(before) or i == 0:
            level = noise.uniform(-1, 1)
        fade = min(1.0, i / (ATTACK * RATE)) * (1 - i / count) ** 1.5
        samples.append(level * fade * sound.get("volume", 0.5))
    return samples


def _note(notes: list[float], done: float, slide: bool) -> float:
    if not slide or len(notes) == 1:
        return notes[int(done * len(notes))]
    place = done * (len(notes) - 1)
    index = int(place)
    return notes[index] * math.pow(notes[index + 1] / notes[index], place - index)
