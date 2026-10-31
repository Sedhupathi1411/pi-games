import os

# Headless: no window, no audio. Must be set before pygame initialises.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
