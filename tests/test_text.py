import pygame

from pigames.engine import text
from pigames.games import updraft


def pixels(surface: pygame.Surface) -> bytes:
    return pygame.image.tobytes(surface, "RGBA")


def test_text_has_no_ligatures() -> None:
    """Pixelify Sans joins "fl" into a glyph that reads like "A"; text.draw must not."""
    pygame.font.init()
    text._font.cache_clear()  # fonts cached by earlier tests died with their pygame.quit()
    text._render.cache_clear()
    font = updraft.assets.path("PixelifySans.ttf")
    shaped = pygame.font.Font(font, 24).render("fly", False, (0, 0, 0))
    drawn = text._render("fly", 24, (0, 0, 0), font, None)
    assert pixels(drawn) != pixels(shaped)
