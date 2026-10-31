# Pi Games

Game console for a Raspberry Pi Zero 2 W (4x A53 @ 1 GHz, 512 MB RAM) on Raspberry Pi OS
Lite (Trixie). Renders straight to DRM/KMS via SDL `kmsdrm`. No X, no window manager.
See README.md for the workflow.

## Rules

- Python 3.13 (matches Trixie). pygame-ce. Run `make check` before calling work done.
- Games live in `src/pigames/games/<name>.py`, subclass `Game`, and export `GAME = Cls`.
  Nothing else registers a game.
- Input goes only through named triggers bound to letters a-z (`controls = {...}`).
  Never read raw keys or GPIO in a game. `q` is reserved (hold = back to menu).
- Draw at the fixed 640x360 (`config.WIDTH/HEIGHT`). No per-frame allocation, file loading
  or text rendering outside `text.draw` (it caches).
- Load assets in `setup()` onto `self`, never at module level: all game modules are imported
  at menu start, so module-level assets cost memory forever (`tests/test_games.py` enforces it).
- Keep game rules in a pygame-free class (see `snake.Board`) and unit test them.
- Favour obvious, local code over clever abstractions: one concept, one place.
- No audio stack. A piezo buzzer over GPIO is planned later.
