from pathlib import Path

import pygame
import pytest

from pigames.build_assets import manifests
from pigames.engine import synth
from pigames.engine.assets import MANIFEST, build, plan, target_size


def make_game(tmp_path: Path, manifest: str) -> Path:
    originals = tmp_path / "assets" / "original"
    originals.mkdir(parents=True)
    for name in ("planeRed1", "planeRed2"):
        pygame.image.save(pygame.Surface((80, 40)), originals / f"{name}.png")
    (tmp_path / MANIFEST).write_text(manifest)
    return tmp_path


def test_builds_resized_copies_and_keeps_originals(tmp_path: Path) -> None:
    game = make_game(tmp_path, '[[build]]\nsource = "plane*.png"\nheight = 20\n')
    for job in plan(game):
        build(job)
    assert pygame.image.load(game / "assets" / "planeRed1.png").get_size() == (40, 20)
    assert pygame.image.load(game / "assets" / "original" / "planeRed1.png").get_size() == (80, 40)


def test_rejects_typos_in_sources(tmp_path: Path) -> None:
    game = make_game(tmp_path, '[[build]]\nsource = "plain*.png"\n')
    with pytest.raises(FileNotFoundError):
        plan(game)


@pytest.mark.parametrize(
    ("resize", "expected"),
    [({"scale": 0.5}, (40, 20)), ({"width": 20}, (20, 10)), ({"size": [7, 9]}, (7, 9))],
)
def test_target_size(resize: dict[str, object], expected: tuple[int, int]) -> None:
    assert target_size((80, 40), resize) == expected


@pytest.mark.parametrize("manifest", manifests(), ids=lambda p: p.parent.name)
def test_built_assets_are_committed(manifest: Path) -> None:
    missing = [str(job.output) for job in plan(manifest.parent) if not job.output.exists()]
    missing += [str(path) for path in synth.sound_files(manifest.parent) if not path.exists()]
    assert not missing, f"run `make assets`: {missing}"


@pytest.mark.parametrize("wave", ["square", "triangle", "noise"])
def test_sounds(wave: str) -> None:
    for slide in (True, False):
        sound = {"name": "x", "wave": wave, "notes": [200, 900], "slide": slide, "seconds": 0.1}
        samples = synth.render(sound)
        assert len(samples) == synth.RATE // 10
        assert 0.2 < max(samples) <= 0.5
        assert abs(samples[0]) < 0.01 and abs(samples[-1]) < 0.01  # no clicks
    with pytest.raises(ValueError):
        synth.render(sound | {"wave": "sine"})
