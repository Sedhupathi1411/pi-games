"""`make assets`: rebuild every game's (and the menu's) resized assets from its originals."""

from pathlib import Path

from pigames.engine.assets import MANIFEST, build, plan

PACKAGE = Path(__file__).parent


def manifests() -> list[Path]:
    """One assets.toml per game package, plus the menu's own (its title font)."""
    return [*sorted(PACKAGE.glob(f"games/*/{MANIFEST}")), PACKAGE / "menu" / MANIFEST]


def main() -> None:
    for manifest in manifests():
        jobs = plan(manifest.parent)
        for job in jobs:
            build(job)
        print(f"{manifest.parent.name}: built {len(jobs)} file(s)")


if __name__ == "__main__":
    main()
