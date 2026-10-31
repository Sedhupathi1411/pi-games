"""Game assets: original files in, resized files out, loaded by name.

A game that has assets is a package:

    games/<name>/
        __init__.py         the game; `assets = Assets(__file__)`
        assets.toml         what to build from the originals (see below)
        assets/original/    files exactly as downloaded, never edited, plus their license
        assets/             built files, written by `make assets` and committed

assets.toml lists output files. Each entry takes one source (or a glob of
several), plus optional resizing. Without resizing it is a straight copy.

    [[build]]
    source = "Planes/plane*.png"   # relative to assets/original/
    height = 32                    # or: width / scale / size = [w, h]
    filter = "smooth"              # "pixel" (default, nearest-neighbour) or "smooth"
    name = "plane"                 # optional: rename (single source only)

To size something differently, edit assets.toml and run `make assets` again;
the originals are never touched.
"""

import shutil
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import pygame

MANIFEST = "assets.toml"


class Assets:
    """Loads built assets of one game. Safe to create at module level: it holds only a path."""

    def __init__(self, package_file: str) -> None:
        self.root = Path(package_file).parent / "assets"

    def image(self, name: str) -> pygame.Surface:
        return pygame.image.load(self.root / f"{name}.png").convert_alpha()

    def sheet(self, name: str, tile: int, *, spacing: int = 0) -> list[pygame.Surface]:
        """Slice a sprite sheet of square `tile`-px cells, row by row: index = row * cols + col.

        The cells share the sheet's pixels (subsurfaces), so slicing costs no memory.
        """
        image = self.image(name)
        step = tile + spacing
        cols = (image.get_width() + spacing) // step
        rows = (image.get_height() + spacing) // step
        return [
            image.subsurface((col * step, row * step, tile, tile))
            for row in range(rows)
            for col in range(cols)
        ]

    def path(self, name: str) -> Path:
        """Path to a built file, e.g. a font: `text.draw(..., font=assets.path("font.ttf"))`."""
        return self.root / name


# --- build step (`make assets`) ------------------------------------------------


@dataclass(frozen=True)
class Job:
    source: Path
    output: Path
    resize: dict[str, Any]
    filter: Literal["pixel", "smooth"]


def plan(game_dir: Path) -> list[Job]:
    """Turn a game's assets.toml into concrete source -> output jobs."""
    manifest = tomllib.loads((game_dir / MANIFEST).read_text())
    originals = game_dir / "assets" / "original"
    jobs = []
    for entry in manifest.get("build", []):
        sources = sorted(originals.glob(entry["source"]))
        if not sources:
            raise FileNotFoundError(f"{game_dir.name}: no file matches {entry['source']!r}")
        if "name" in entry and len(sources) > 1:
            raise ValueError(
                f"{game_dir.name}: 'name' needs a single source, got {entry['source']!r}"
            )
        resize = {key: entry[key] for key in ("width", "height", "scale", "size") if key in entry}
        for source in sources:
            name = entry.get("name", source.stem) + source.suffix
            jobs.append(
                Job(source, game_dir / "assets" / name, resize, entry.get("filter", "pixel"))
            )
    return jobs


def build(job: Job) -> None:
    job.output.parent.mkdir(parents=True, exist_ok=True)
    if not job.resize:
        shutil.copyfile(job.source, job.output)
        return
    loaded = pygame.image.load(job.source)
    image = pygame.Surface(loaded.get_size(), pygame.SRCALPHA, 32)  # paletted PNGs -> 32-bit
    image.blit(loaded, (0, 0))
    size = target_size(image.get_size(), job.resize)
    scale = pygame.transform.smoothscale if job.filter == "smooth" else pygame.transform.scale
    pygame.image.save(scale(image, size), job.output)


def target_size(original: tuple[int, int], resize: dict[str, Any]) -> tuple[int, int]:
    width, height = original
    if "size" in resize:
        return int(resize["size"][0]), int(resize["size"][1])
    if "scale" in resize:
        factor = float(resize["scale"])
    elif "width" in resize:
        factor = resize["width"] / width
    else:
        factor = resize["height"] / height
    return max(1, round(width * factor)), max(1, round(height * factor))
