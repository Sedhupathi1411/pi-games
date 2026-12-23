"""`make assets`: rebuild every game's (and the menu's) resized assets and its sounds."""

from pathlib import Path

from pigames.engine import synth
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
        sounds = synth.sound_files(manifest.parent)
        for path, sound in sounds.items():
            synth.write(path, sound)
        print(f"{manifest.parent.name}: built {len(jobs)} file(s), {len(sounds)} sound(s)")


if __name__ == "__main__":
    main()
