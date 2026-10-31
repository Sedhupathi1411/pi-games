"""Level unlocks and per-level records, for any game with a list of levels.

Saved in the game's own Storage (one JSON file per game, under ~/.local/state/pigames),
so progress survives reboots and updates:

    self.progress = Progress(self.storage, levels=6, lower_is_better={"time"})
    if self.progress.is_unlocked(level): ...
    new_records = self.progress.finish(level, time=41.2, coins=18, gems=2)
    self.progress.best(level)  # {"time": 41.2, "coins": 18, "gems": 2}

Levels are numbered from 0. Finishing a level unlocks the next one.
"""

from collections.abc import Collection
from typing import Any

from pigames.engine.storage import Storage

KEY = "progress"


class Progress:
    def __init__(
        self, storage: Storage, *, levels: int, lower_is_better: Collection[str] = ()
    ) -> None:
        self.storage = storage
        self.levels = levels
        self.lower_is_better = frozenset(lower_is_better)

    @property
    def unlocked(self) -> int:
        """How many levels can be played (always at least the first)."""
        count = self._data().get("unlocked")
        return max(1, min(self.levels, count)) if isinstance(count, int) else 1

    def is_unlocked(self, level: int) -> bool:
        return 0 <= level < self.unlocked

    def best(self, level: int) -> dict[str, float]:
        """Best result per score name; empty if the level was never finished."""
        record = self._records().get(str(level))
        if not isinstance(record, dict):
            return {}
        return {name: value for name, value in record.items() if isinstance(value, int | float)}

    def finish(self, level: int, **scores: float) -> set[str]:
        """Record a finished run, unlock the next level, return the names of new records."""
        best = self.best(level)
        improved = {name for name, value in scores.items() if self._beats(name, value, best)}
        records = self._records()
        records[str(level)] = best | {name: scores[name] for name in improved}
        unlocked = max(self.unlocked, min(self.levels, level + 2))
        self.storage.set(KEY, {"unlocked": unlocked, "best": records})
        return improved

    def _beats(self, name: str, value: float, best: dict[str, float]) -> bool:
        if name not in best:
            return True
        return value < best[name] if name in self.lower_is_better else value > best[name]

    def _data(self) -> dict[str, Any]:
        return self.storage.get(KEY, {})

    def _records(self) -> dict[str, Any]:
        records = self._data().get("best")
        return dict(records) if isinstance(records, dict) else {}
