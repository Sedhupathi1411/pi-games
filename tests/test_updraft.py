import random

import pygame
import pytest

from pigames.games import updraft
from pigames.games.updraft.world import (
    BOTTOM_TIP_RANGE,
    FLAP_SPEED,
    GLIDE_MAX_FALL,
    GROUND_Y,
    PLANE_RADIUS,
    PLANE_X,
    ROCK_HEIGHT,
    ROCK_WIDTH,
    TOP_TIP_RANGE,
    Gate,
    Star,
    World,
    circle_hits_triangle,
)

DT = 1 / 60
TRIANGLE = ((0.0, 100.0), (80.0, 100.0), (50.0, 0.0))  # a spire, tip at (50, 0)


def calm_world(**kwargs: object) -> World:
    """A world with no gates spawning, so a test controls every obstacle."""
    world = World(rng=random.Random(1), **kwargs)  # type: ignore[arg-type]
    world.until_next_gate = float("inf")
    return world


@pytest.mark.parametrize(
    ("center", "hit"),
    [
        ((50, 50), True),  # inside
        ((-5, 90), True),  # 8.9px from the left edge
        ((50, -20), False),  # above the tip
        ((90, 20), False),  # beside the slope
    ],
)
def test_circle_vs_triangle(center: tuple[float, float], hit: bool) -> None:
    assert circle_hits_triangle(center, 12, TRIANGLE) is hit


def test_tap_climbs_and_gravity_pulls_down() -> None:
    world = calm_world()
    world.step(DT, flap=True, glide=False)
    assert world.vy < 0
    for _ in range(60):
        world.step(DT, flap=False, glide=False)
    assert world.vy > 0


def test_holding_glides_at_a_gentle_fall() -> None:
    world = calm_world(vy=300.0)
    world.step(DT, flap=False, glide=True)
    assert world.vy == GLIDE_MAX_FALL


def test_hitting_the_ground_crashes() -> None:
    world = calm_world(y=GROUND_Y - PLANE_RADIUS - 1, vy=200.0)
    world.step(DT, flap=False, glide=False)
    assert not world.alive


def test_the_sky_is_a_ceiling_not_a_wall() -> None:
    world = calm_world(y=PLANE_RADIUS, vy=FLAP_SPEED)
    world.step(DT, flap=True, glide=False)
    assert world.alive
    assert world.y == PLANE_RADIUS


def test_flying_into_a_spire_crashes() -> None:
    world = calm_world(y=250.0)
    world.gates = [Gate(x=PLANE_X - ROCK_WIDTH / 2, bottom_tip=200.0)]
    world.step(DT, flap=False, glide=True)
    assert not world.alive


def test_passing_a_gate_and_grabbing_its_star_scores() -> None:
    world = calm_world(y=150.0)
    gate = Gate(x=PLANE_X - 60, top_tip=60.0, bottom_tip=240.0, star=Star(150.0, "Gold"))
    world.gates = [gate]
    for _ in range(30):
        world.step(DT, flap=world.vy > 60, glide=True)  # hover through the middle
    assert world.alive
    assert gate.passed and gate.star is None
    assert world.score == 1 + 3


@pytest.mark.parametrize("seed", range(20))
def test_generated_gates_are_always_passable(seed: int) -> None:
    world = World(rng=random.Random(seed))
    for elapsed in (0, 30, 120):  # early, mid, late difficulty
        world.time = elapsed
        gate = world._new_gate(0)
        if gate.top_tip is not None:
            assert TOP_TIP_RANGE[0] <= gate.top_tip <= TOP_TIP_RANGE[1]
        if gate.bottom_tip is not None:
            assert BOTTOM_TIP_RANGE[0] <= gate.bottom_tip <= BOTTOM_TIP_RANGE[1]
        if gate.top_tip is not None and gate.bottom_tip is not None:
            assert gate.bottom_tip - gate.top_tip >= world.corridor - 1e-9


def test_rock_geometry_matches_the_built_sprites() -> None:
    for name in ("rock", "rockDown", "rockGrass", "rockIceDown"):
        assert pygame.image.load(updraft.assets.path(f"{name}.png")).get_size() == (
            ROCK_WIDTH,
            ROCK_HEIGHT,
        )


def test_events_tell_what_happened() -> None:
    world = calm_world()
    seen: set[str] = set()
    while world.alive:
        world.step(DT, flap=False, glide=False)
        seen.update(world.events)
    assert seen == {"crash"}
    world.step(DT, flap=False, glide=False)
    assert not world.events
