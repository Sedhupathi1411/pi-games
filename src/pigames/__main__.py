"""Entry point: `pigames` (menu) or `pigames --game snake` (jump straight into a game)."""

import argparse
import logging

from pigames.engine.app import App
from pigames.engine.game import Game
from pigames.games import discover
from pigames.menu import Menu


def main() -> int:
    parser = argparse.ArgumentParser(prog="pigames")
    parser.add_argument("--fullscreen", action="store_true", help="used on the Pi")
    parser.add_argument("--game", help="skip the menu and open this game (module name)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    first: type[Game] = Menu
    if args.game:
        by_name = {game.__module__.rsplit(".", 1)[-1]: game for game in discover()}
        if args.game not in by_name:
            parser.error(f"unknown game {args.game!r}; available: {', '.join(sorted(by_name))}")
        first = by_name[args.game]
    return App(fullscreen=args.fullscreen).run(first)


if __name__ == "__main__":
    raise SystemExit(main())
