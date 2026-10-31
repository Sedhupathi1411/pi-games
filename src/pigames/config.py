"""Console-wide settings. Every game shares these."""

# Logical resolution every game draws at. The GPU upscales it to the monitor
# (3x for 1080p, 2x for 720p), so the Pi only ever pushes 640x360 pixels.
WIDTH = 640
HEIGHT = 360
FPS = 60

# Reserved system trigger: hold this key to leave a game and return to the menu.
# Games may not bind it.
EXIT_KEY = "q"
EXIT_HOLD_SECONDS = 1.0
