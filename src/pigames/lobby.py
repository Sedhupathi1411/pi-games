"""What the screen shows between games when a phone is the controller."""

import pygame

from pigames.engine import Game, text


class Lobby(Game):
    title = "Pi Games"
    controls = {}

    def draw(self, screen: pygame.Surface) -> None:
        center = screen.get_rect().center
        text.draw(screen, "Choose a game on your phone", center, anchor="center")
