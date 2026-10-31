import pytest

from pigames.engine.controls import Controls
from tests.helpers import key


def test_press_hold_release_lifecycle() -> None:
    controls = Controls({"jump": "w"})
    controls.handle(key("w", down=True))
    assert controls.pressed("jump")
    assert controls.held("jump")

    controls.new_frame(0.5)
    assert not controls.pressed("jump")  # pressed lasts one frame only
    assert controls.held_for("jump") == 0.5

    controls.handle(key("w", down=False))
    assert controls.released("jump")
    assert not controls.held("jump")


def test_keys_not_bound_are_ignored() -> None:
    controls = Controls({"jump": "w"})
    controls.handle(key("x", down=True))
    assert not controls.held("jump")


def test_unknown_trigger_name_fails_loudly() -> None:
    with pytest.raises(KeyError, match="jmup"):
        Controls({"jump": "w"}).pressed("jmup")


@pytest.mark.parametrize("bindings", [{"jump": "W"}, {"jump": "space"}, {"a": "w", "b": "w"}])
def test_invalid_bindings_are_rejected(bindings: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        Controls(bindings)
