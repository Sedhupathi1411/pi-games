import os
import tempfile
from collections.abc import Iterator

# Headless: no window, no audio. Must be set before pygame initialises.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
# Never touch the real saved settings / high scores.
os.environ["XDG_STATE_HOME"] = tempfile.mkdtemp(prefix="pigames-test-")

import pytest

from pigames.engine import text


@pytest.fixture(autouse=True)
def fresh_text_cache() -> Iterator[None]:
    """Cached fonts die with a test's pygame.quit(); never hand them to the next test."""
    yield
    text._font.cache_clear()
    text._render.cache_clear()
