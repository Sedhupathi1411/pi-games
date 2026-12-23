"""Entry point: `pigames` (menu) or `pigames --game snake` (jump straight into a game)."""

import argparse
import logging
from pathlib import Path

import pygame

from pigames import config
from pigames.engine.app import App
from pigames.engine.game import Game
from pigames.games import discover
from pigames.lobby import Lobby
from pigames.menu import Menu


def main() -> int:
    parser = argparse.ArgumentParser(prog="pigames")
    parser.add_argument("--fullscreen", action="store_true", help="used on the Pi")
    parser.add_argument("--game", help="skip the menu and open this game (module name)")
    parser.add_argument("--screenshot", type=Path, help="run --frames frames, save a PNG, exit")
    parser.add_argument("--frames", type=int, default=30, help="frames before --screenshot")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    first: type[Game] = Menu
    by_name = {game.key(): game for game in discover()} if args.game else {}
    if args.game:
        if args.game not in by_name:
            parser.error(f"unknown game {args.game!r}; available: {', '.join(sorted(by_name))}")
        first = by_name[args.game]
    app = App(fullscreen=args.fullscreen)
    if app.has_phone:
        app.games = by_name
        app.open(Lobby)
    if args.screenshot:
        app.open(first)
        for _ in range(args.frames):
            app.tick(1 / config.FPS)
        args.screenshot.parent.mkdir(parents=True, exist_ok=True)
        pygame.image.save(app.screen, args.screenshot)
        return 0
    return app.run(first)


if __name__ == "__main__":
    raise SystemExit(main())
