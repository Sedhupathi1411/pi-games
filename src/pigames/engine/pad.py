"""What the phone's controller offers right now, and the matching hints on the screen.

The player looks at the TV, not at the phone. So a game says which controls work at the moment
(`Game.pad`); the phone hides all others, and `draw_hints` explains the rest on the TV.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pygame

from pigames.engine import text

Color = tuple[int, int, int]


@dataclass(frozen=True)
class Pad:
    """Each control's meaning in a word or two; empty hides it."""

    left_right: str = ""
    up_down: str = ""
    aim: str = ""  # an area to drag on instead of the pad: `Controls.dragged`
    a: str = ""  # letter j
    b: str = ""  # letter k
    x: str = ""  # letter u
    y: str = ""  # letter i

    def message(self) -> dict[str, Any]:
        directions = ["left", "right"] * bool(self.left_right) + ["up", "down"] * bool(self.up_down)
        if self.aim:
            directions = ["aim"]
        buttons = {name: label for name in "abxy" if (label := getattr(self, name))}
        return {"directions": directions, "buttons": buttons}


ICON = 15
GAP = 6  # between an icon and its label
SPACE = 24  # between hints


def draw_hints(
    screen: pygame.Surface,
    pad: Pad,
    center: tuple[int, int],
    *,
    font: Path | None = None,
    size: int = 16,
    color: Color = text.WHITE,
    outline: Color | None = None,
) -> None:
    """One centred line, such as "<cross> Level   <dot> Play"."""
    hints = [
        (icon, label)
        for icon, label in (
            ("left_right", pad.left_right),
            ("up_down", pad.up_down),
            ("aim", pad.aim),
            *((name, getattr(pad, name)) for name in "abxy"),
        )
        if label
    ]
    lone = sum(1 for icon, _ in hints if icon in "abxy") == 1
    widths = [ICON + GAP + text.width(label, size=size, font=font) for _, label in hints]
    x = center[0] - (sum(widths) + SPACE * (len(hints) - 1)) // 2
    for (icon, label), width in zip(hints, widths, strict=True):
        _draw_icon(screen, "only" if lone and icon in "abxy" else icon, (x, center[1] - 7), color)
        text.draw(screen, label, (x + ICON + GAP, center[1]), size=size, color=color,
                  anchor="midleft", font=font, outline=outline)  # fmt: skip
        x += width + SPACE


def _draw_icon(screen: pygame.Surface, icon: str, pos: tuple[int, int], color: Color) -> None:
    """15 x 15 pixels: arrows, or the round buttons as they sit on the phone."""
    x, y = pos
    if icon == "left_right":
        pygame.draw.polygon(screen, color, [(x, y + 7), (x + 5, y + 2), (x + 5, y + 12)])
        pygame.draw.polygon(screen, color, [(x + 14, y + 7), (x + 9, y + 2), (x + 9, y + 12)])
    elif icon == "up_down":
        pygame.draw.polygon(screen, color, [(x + 7, y), (x + 2, y + 5), (x + 12, y + 5)])
        pygame.draw.polygon(screen, color, [(x + 7, y + 14), (x + 2, y + 9), (x + 12, y + 9)])
    elif icon == "aim":
        pygame.draw.circle(screen, color, (x + 7, y + 7), 5, 1)
        for dx, dy in ((0, -7), (0, 4), (-7, 0), (4, 0)):
            end = (x + 7 + dx + 3 * (dx != 0), y + 7 + dy + 3 * (dy != 0))
            pygame.draw.line(screen, color, (x + 7 + dx, y + 7 + dy), end)
    elif icon == "only":
        pygame.draw.circle(screen, color, (x + 7, y + 7), 6)
    else:
        for name, (dx, dy) in {"a": (7, 12), "b": (12, 7), "x": (2, 7), "y": (7, 2)}.items():
            pygame.draw.circle(screen, color, (x + dx, y + dy), 3 if name == icon else 1)
