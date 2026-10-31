import pygame


def key(letter: str, *, down: bool) -> pygame.event.Event:
    event_type = pygame.KEYDOWN if down else pygame.KEYUP
    return pygame.event.Event(event_type, key=getattr(pygame, f"K_{letter}"))
