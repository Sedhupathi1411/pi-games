"""Text drawing with caching: rendering glyphs is slow on the Pi, blitting is cheap."""

from functools import cache, lru_cache
from typing import Literal

import pygame

Color = tuple[int, int, int]
Anchor = Literal["topleft", "midtop", "center", "topright"]

WHITE: Color = (240, 240, 240)
GREY: Color = (120, 120, 120)


def draw(
    screen: pygame.Surface,
    text: str,
    pos: tuple[int, int],
    *,
    size: int = 24,
    color: Color = WHITE,
    anchor: Anchor = "topleft",
) -> None:
    surface = _render(text, size, color)
    rect = surface.get_rect(**{anchor: pos})
    screen.blit(surface, rect)


@lru_cache(maxsize=256)
def _render(text: str, size: int, color: Color) -> pygame.Surface:
    return _font(size).render(text, False, color)  # no antialiasing: crisper and faster


@cache
def _font(size: int) -> pygame.font.Font:
    return pygame.font.Font(None, size)
