from pathlib import Path

from pigames.engine.storage import Storage


def test_values_survive_a_restart(tmp_path: Path) -> None:
    Storage("game", tmp_path).set("best", 12)
    assert Storage("game", tmp_path).get("best", 0) == 12


def test_missing_corrupt_or_wrongly_typed_values_fall_back_to_default(tmp_path: Path) -> None:
    assert Storage("new", tmp_path).get("best", 0) == 0
    (tmp_path / "bad.json").write_text("{not json")
    assert Storage("bad", tmp_path).get("best", 0) == 0
    store = Storage("typed", tmp_path)
    store.set("best", "twelve")
    assert store.get("best", 0) == 0
