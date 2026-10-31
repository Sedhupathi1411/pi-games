"""`make assets`: rebuild every game's resized assets from its originals."""

from pathlib import Path

from pigames.engine.assets import MANIFEST, build, plan

GAMES = Path(__file__).parent / "games"


def main() -> None:
    for manifest in sorted(GAMES.glob(f"*/{MANIFEST}")):
        jobs = plan(manifest.parent)
        for job in jobs:
            build(job)
        print(f"{manifest.parent.name}: built {len(jobs)} file(s)")


if __name__ == "__main__":
    main()
