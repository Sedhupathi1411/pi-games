from pathlib import Path

from pigames.engine.progress import Progress
from pigames.engine.storage import Storage


def make(tmp_path: Path) -> Progress:
    return Progress(Storage("game", root=tmp_path), levels=3, lower_is_better={"time"})


def test_only_the_first_level_starts_unlocked(tmp_path: Path) -> None:
    progress = make(tmp_path)
    assert progress.unlocked == 1
    assert progress.is_unlocked(0)
    assert not progress.is_unlocked(1)
    assert progress.best(0) == {}


def test_finishing_unlocks_the_next_level_and_never_past_the_last(tmp_path: Path) -> None:
    progress = make(tmp_path)
    progress.finish(0, time=10.0)
    assert progress.unlocked == 2
    progress.finish(2, time=10.0)
    assert progress.unlocked == 3
    progress.finish(0, time=10.0)  # replaying an early level never locks later ones
    assert progress.unlocked == 3


def test_keeps_the_best_of_each_score_separately(tmp_path: Path) -> None:
    progress = make(tmp_path)
    assert progress.finish(0, time=30.0, gems=1) == {"time", "gems"}
    assert progress.finish(0, time=40.0, gems=3) == {"gems"}  # slower, but more gems
    assert progress.finish(0, time=25.0, gems=0) == {"time"}
    assert progress.best(0) == {"time": 25.0, "gems": 3}


def test_survives_a_restart(tmp_path: Path) -> None:
    make(tmp_path).finish(0, time=12.5)
    reloaded = make(tmp_path)
    assert reloaded.unlocked == 2
    assert reloaded.best(0) == {"time": 12.5}


def test_ignores_garbage_in_the_save_file(tmp_path: Path) -> None:
    storage = Storage("game", root=tmp_path)
    storage.set("progress", {"unlocked": "lots", "best": {"0": {"time": "fast"}}})
    progress = Progress(storage, levels=3)
    assert progress.unlocked == 1
    assert progress.best(0) == {}
