"""Text drawing with caching: rendering glyphs is slow on the Pi, blitting is cheap."""

from functools import cache, lru_cache
from pathlib import Path
from typing import Literal

import pygame

Color = tuple[int, int, int]
Anchor = Literal["topleft", "midtop", "center", "midleft", "topright"]

WHITE: Color = (240, 240, 240)
GREY: Color = (120, 120, 120)
NO_LIGATURE = "\u200c"  # zero-width non-joiner


def draw(
    screen: pygame.Surface,
    text: str,
    pos: tuple[int, int],
    *,
    size: int = 24,
    color: Color = WHITE,
    anchor: Anchor = "topleft",
    font: Path | None = None,
    outline: Color | None = None,
    smooth: bool = False,
) -> None:
    """Draw `text` with `font` (a .ttf path, e.g. `assets.path("font.ttf")`) or the default.

    Pixel fonts stay crisp only at multiples of their design size, e.g. 8, 16, 24.
    `outline` adds a border in that colour so text reads on any background.
    `smooth` antialiases: for non-pixel fonts, which look jagged without it.
    """
    surface = _render(text, size, color, font, outline, smooth=smooth)
    rect = surface.get_rect(**{anchor: pos})
    screen.blit(surface, rect)


@lru_cache(maxsize=256)
def width(text: str, *, size: int = 24, font: Path | None = None) -> int:
    return _font(font, size).size(NO_LIGATURE.join(text))[0]


@lru_cache(maxsize=256)
def _render(
    text: str,
    size: int,
    color: Color,
    font: Path | None,
    outline: Color | None,
    *,
    smooth: bool = False,
) -> pygame.Surface:
    # No ligatures: in pixel fonts a joined "fl" reads like "A". pygame can't switch them
    # off, but an invisible zero-width non-joiner between characters stops the shaper.
    text = NO_LIGATURE.join(text)
    fill = _font(font, size).render(text, smooth, color)  # pixel fonts: crisper and faster
    if outline is None:
        return fill
    # Stamp the text in the outline colour around all 8 neighbours, then the fill on top.
    # Thin enough not to fill the holes in letters: 1px up to size 31, then grows with size.
    width = max(1, size // 16)
    border = _font(font, size).render(text, smooth, outline)
    surface = pygame.Surface(
        (fill.get_width() + 2 * width, fill.get_height() + 2 * width), pygame.SRCALPHA
    )
    for dx in (-width, 0, width):
        for dy in (-width, 0, width):
            surface.blit(border, (width + dx, width + dy))
    surface.blit(fill, (width, width))
    return surface


@cache
def _font(path: Path | None, size: int) -> pygame.font.Font:
    return pygame.font.Font(path, size)
