# Pi Games

A tiny game console for the Raspberry Pi Zero 2 W. It boots straight into a
game menu, renders directly to DRM/KMS (no X, no desktop), and updates itself
from git.

## Develop

```sh
make dev               # the console in a window
make play GAME=snake   # jump straight into one game
make shot GAME=snake   # headless screenshot -> screenshots/snake.png
make check             # lint, format check, type check, tests (same as CI)
make fix               # auto-format and auto-fix lint
```

Requires [uv](https://docs.astral.sh/uv/). Python 3.13 is pinned to match
Raspberry Pi OS Trixie; uv fetches it automatically.

## Add a game

Create `src/pigames/games/<name>.py`:

```python
from pigames.engine import Game, text


class Pong(Game):
    title = "Pong"
    controls = {"up": "w", "down": "s"}  # trigger name -> letter

    def setup(self): ...  # build initial state
    def update(self, dt): ...  # self.input.pressed("up") / held / released / held_for
    def draw(self, screen): ...  # 640x360 surface


GAME = Pong
```

That's it: the menu discovers it, and the test suite automatically smoke-tests
it. Put the rules in a plain class with no pygame in it, like `Board` in
`snake.py`, so they can be unit tested.

### Assets, fonts and screen size

The screen is fixed at 640x360. A game may draw on a smaller centred area
(`size = (360, 360)` for square, `(202, 360)` for portrait) if its design needs
it, but full-screen 16:9 is preferred.

Games with assets are packages. Downloads go untouched into
`games/<name>/assets/original/`. `games/<name>/assets.toml` declares resized
copies, and `make assets` builds them (format in `src/pigames/engine/assets.py`).
Each game can ship its own pixel font. Credit every third-party asset in
[CREDITS.md](CREDITS.md), and only use licenses that allow redistribution,
because this repo is public.

### Shared building blocks

Reuse these instead of writing your own (each module's docstring shows usage):

- `engine/tilemap.py`: levels as text grids (`TileMap.parse`) and boxes that slide
  through them without passing walls (`move`, with one-way platforms). No pygame,
  so rules built on it are unit testable.
- `engine/progress.py`: level unlocks and per-level best scores, saved in the
  game's storage (`~/.local/state/pigames/<game>.json`).
- `Assets.sheet(name, tile)`: slice a packed sprite sheet into tiles.

### Controls

Games never see buttons or GPIO pins, only **named triggers** bound to
**letters a-z**. Typos fail loudly: an unknown trigger raises, and a letter
bound twice is rejected.

- `q` is reserved: **hold it for 1s** to leave any game and return to the menu.
- Convention so games agree on the physical buttons: `w a s d` = directions,
  `j` = primary/select, `k` = secondary.

On the Pi, each GPIO button becomes a real key press in the kernel, so the
same code runs unchanged. One line per button in `/boot/firmware/config.txt`
(button wired between the pin and GND; the internal pull-up is on by default):

```ini
dtoverlay=gpio-key,gpio=17,keycode=17,label="w"   # KEY_W = 17
dtoverlay=gpio-key,gpio=27,keycode=36,label="j"   # KEY_J = 36
```

Keycodes are in `/usr/include/linux/input-event-codes.h`.

**With a phone:** [Pi TV](https://github.com/Sedhupathi1411/rpi-setup) reads `pitv.toml`, shows
the controller named there on the phone, and sends its buttons over a socket
(`engine/remote.py`). A new game needs an entry in `pitv.toml`; a test checks that it covers
every control.

### Staying within the Pi Zero 2 W's limits

The Pi has 4x 1 GHz Cortex-A53 cores and 512 MB of RAM:

- Everything draws at 640x360; the GPU upscales it to the monitor.
- Drawing is CPU work. Keep scenes simple, and pre-render backgrounds onto a
  surface once in `setup()` instead of redrawing them every frame.
- Use `text.draw` for text: it caches rendered strings.
- Don't load files or create surfaces inside `update`/`draw`.
- **Load assets (images, fonts, pre-rendered surfaces) in `setup()` and keep them
  on `self`, never at module level.** Every game module is imported when the menu
  starts, so module-level assets would stay in memory for the whole session, and
  memory would grow with each game installed. Assets on `self` are freed when the
  game closes. A test enforces this for every game.

## Release pipeline

```
push to main ──> CI (make check) ──green──> fast-forward `stable` ──> Pi: menu ▸ Check for updates
```

The Pi tracks `stable`, so it only ever receives commits that passed CI. The
updater does `git pull --ff-only`, then exits; systemd restarts the console,
and `deploy/run.sh` syncs any dependency changes before launching.

## Set up a Pi

1. Flash **Raspberry Pi OS Lite (64-bit)** with Raspberry Pi Imager; enable
   SSH and Wi-Fi in its settings.
2. SSH in and run:
   ```sh
   curl -fsSL https://raw.githubusercontent.com/Sedhupathi1411/pi-games/main/deploy/setup-pi.sh \
     | sh -s -- https://github.com/Sedhupathi1411/pi-games.git
   sudo reboot
   ```
3. Logs: `journalctl -u pi-games -f`

Optional, in `/boot/firmware/cmdline.txt` (keep it on one line): append
`video=HDMI-A-1:1280x720@60` so the Pi outputs 720p, which is less work than
1080p (the monitor upscales), and `consoleblank=0 logo.nologo
vt.global_cursor_default=0` for a clean boot screen.

## Layout

```
src/pigames/
  config.py          resolution, FPS, reserved exit key
  engine/            Game base class, Controls (key manager), App loop, cached text
  games/             one module per game; registry in __init__.py
  menu/              home screen + update flow, settings (power off, restart, reset data)
  power.py           power off / reboot (only on the Pi)
  updater.py         git fetch / fast-forward pull
deploy/              Pi setup script, systemd unit, launcher
```
