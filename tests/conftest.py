import os
import tempfile

# Headless: no window, no audio. Must be set before pygame initialises.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
# Never touch the real saved settings / high scores.
os.environ["XDG_STATE_HOME"] = tempfile.mkdtemp(prefix="pigames-test-")
