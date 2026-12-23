# Pi Games

Game console for a Raspberry Pi Zero 2 W (4x A53 @ 1 GHz, 512 MB RAM) on Raspberry Pi OS
Lite (Trixie). Renders straight to DRM/KMS via SDL `kmsdrm`. No X, no window manager.
See README.md for the workflow.

## Rules

- Python 3.13 (matches Trixie). pygame-ce. Run `make check` before calling work done.
- Favour obvious, local code over clever abstractions: one concept, one place.
- Games never touch `pygame.mixer`: `self.effect()` plays on the speaker connected to the Pi, or on
  the phone if there is none (`engine/speaker.py`).

### Screen

- The screen is **fixed at 640x360** (`config.WIDTH/HEIGHT`), upscaled 3x to the 1080p
  monitor. Never change it; design every game and asset for it.
- Prefer full-screen 16:9 games. If a game truly needs it, set `size = (360, 360)` (square)
  or a portrait size like `(202, 360)`; the engine centres it with black borders.

### Games

- A game is `src/pigames/games/<name>.py`, or a package `games/<name>/` if it has assets.
  It subclasses `Game` and exports `GAME = Cls`. Nothing else registers a game.
- Input goes only through named triggers bound to letters a-z (`controls = {...}`).
  Never read raw keys or GPIO in a game. `q` is reserved (hold = back to menu).
- Keep game rules in a pygame-free class (see `snake/world.py`) and unit test them.
- Settings and high scores go through `self.storage` (persisted JSON), never ad-hoc files.
  Games with levels use `engine/progress.py` (unlocks + per-level bests) on top of it.
- Reuse the shared engine blocks before writing new ones: `engine/tilemap.py` (text-grid
  levels + box-vs-tile collision), `engine/progress.py`, `Assets.sheet()` (slice packed
  sprite sheets). Something two games need belongs in `engine/`, generic and tested.
- Each game may ship its own font (a pixel .ttf in its assets). Draw text only via
  `text.draw(..., font=assets.path("x.ttf"))`. It caches; use multiples of the font's pixel size.

### Phone (the controller, through Pi TV)

- The player looks at the TV, not at the phone. Never name keys or letters on the screen: return a
  `Pad` from `Game.pad()` for each state of the game, with only the controls that work in it, and
  draw it with `engine/pad.py: draw_hints`.
- `self.effect("coin")` plays `assets/sounds/coin.wav` and vibrates per `buzzes["coin"]`. Let the
  world report events and pass them on (see Latchkey). Vibrate for things that matter only:
  every button press already ticks.
- Sounds are described in `assets.toml` and made by `make assets` (`engine/synth.py`).
- `Pad(aim=...)` turns the pad into an area to drag on; read `self.input.dragged`. In `pitv.toml`,
  layout `stick` allows diagonals and `flick` gives one direction at a time.
- `a` (letter j) is the main action, `b` (k) goes back. The engine draws the pause screen.

### Performance

- No per-frame allocation, file loading or uncached text rendering.
- Load assets in `setup()` onto `self`, never at module level: all game modules are imported
  at menu start, so module-level assets cost memory forever (`tests/test_games.py` enforces it).

### Assets

- Keep downloaded files **untouched** in `games/<name>/assets/original/`, with their license.
- Declare the resized versions in `games/<name>/assets.toml` and run `make assets`. That writes
  the built files to `games/<name>/assets/`; commit them, the Pi never builds. To resize, edit
  the manifest and rebuild; never hand-edit the built files. Format: `engine/assets.py`.
- Only use assets whose license allows redistribution in this **public** repo (CC0, CC-BY,
  OFL...). "No redistribution" licenses (common on itch.io free packs) are not OK.
- Every third-party asset (art, fonts, sounds) gets an entry in `CREDITS.md` (what, author,
  source URL, license, which game) in the same commit that adds it.

## Workflow (saves rediscovery)

- `make dev` / `make play GAME=x` (window) · `make shot GAME=x FRAMES=n` (headless PNG in
  `screenshots/`; view it to check visuals; the monitor shows it 3x) · `make assets` · `make check`.
- New game checklist: package `games/<name>/` -> originals + license in `assets/original/` ->
  `assets.toml` -> `make assets` -> rules in a pure `world.py` with tests -> `__init__.py` draws
  -> `CREDITS.md` row -> `make check` -> `make shot`. Generic tests already smoke-run every game,
  enforce no module-level assets and that built assets are committed.
- Games are original designs. A genre is fine (one-button flyer, snake-like); don't clone a
  specific existing game's design or name.
- Releases: push `main`; CI runs `make check` and fast-forwards `stable`, which the Pi pulls.

## Learned

- Asset sources: Kenney (kenney.nl, CC0) is the default. Its downloads need a browser, so ask the
  user to download and extract into ~/Downloads. OFL fonts can be fetched directly from
  `github.com/google/fonts/raw/main/ofl/<name>/`.
- Text on light/pastel art: **dark fill + light `outline=`** (white text on pale sky was
  unreadable). Thick outlines fill letter holes; the engine uses size//16.
- Pixel fonts: check crisp sizes once (Pixelify Sans: 16/24/32/48). Ligatures are disabled in
  `text.draw` (Pixelify's "fl" looked like "A").
- Collisions: geometric hitboxes (circle, triangles) in the pure rules module, sized *inside* the
  sprite: forgive scratches rather than cause ghost hits from transparent pixels. Measure the
  sprite's alpha to place them.
- Precompute rotations and other per-sprite transforms in setup / on settings change, never per frame.
- Kenney pixel packs: use the `Tilemap/*_packed.png` sheets (no spacing), scale exactly 2x with
  the default "pixel" filter, slice with `assets.sheet()`. Pixel Platformer terrain is a 4x4 autotile
  set per row: open-both / open-left / closed / open-right (see `latchkey.ground_tile`).
- Smooth (non-pixel) art: build with `filter = "smooth"`, pass `smooth=True` to `text.draw`, and
  pre-rotate with `rotozoom` in setup. Never `set_alpha(None)` on a per-pixel-alpha sprite you
  reuse: it drops the alpha (black box). Fade with `set_alpha(n)` and restore with 255.
- Kenney Pirate Pack: ship art points its bow DOWN; island tiles have no inside corners, so
  islands are rectangles (`broadside.world.islands` enforces it).
- Enemy AI that shoots: lead the target by relative velocity, or two ships circle each other
  forever; under-lead on purpose (Broadside: 60%) so dodging works. Probe for land at 2 distances.
- Platformer level design: check jump reach against the physics constants (Latchkey: 3 tiles up,
  3-4 across) and that the way back exists when the goal makes you return (a ladder was missing).
- Score goals for aim games: tune them with a bot that plays like a person (Midway: ~0.9s per
  target on buttons, aim wobble, wind misjudged by +-35%). A perfect bot scored ~5x more.
