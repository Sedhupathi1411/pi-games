"""Tiny persistent key-value store per game (settings, high scores).

Stored as JSON under $XDG_STATE_HOME/pigames (default ~/.local/state/pigames).
Writes happen only on `set`, so the SD card isn't written every frame.
"""

import json
import logging
import os
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)


def default_root() -> Path:
    state_home = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(state_home) / "pigames"


class Storage:
    def __init__(self, name: str, root: Path | None = None) -> None:
        self.path = (root or default_root()) / f"{name}.json"
        self._data = self._read()

    def get[T](self, key: str, default: T) -> T:
        value = self._data.get(key, default)
        return value if isinstance(value, type(default)) else default

    def set(self, key: str, value: Any) -> None:
        self._data[key] = value
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2))
        tmp.replace(self.path)  # atomic: a power cut never leaves a half-written file

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text())
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            log.warning("ignoring unreadable %s", self.path)
            return {}
        return data if isinstance(data, dict) else {}
