import random
import statistics

import pytest

from pigames.config import WIDTH
from pigames.games.midway.world import (
    AIM_MAX,
    AIM_START,
    AIM_TOP,
    CLIP,
    CURTAIN_X,
    DRAG,
    DUCK,
    GUST_WARNING,
    LANES,
    MAX_CHAIN,
    RELOAD_TIME,
    WHITE,
    WHITE_PENALTY,
    Crosshair,
    Target,
    Wind,
    World,
    goal,
)

DT = 1 / 60
BACK, MIDDLE, FRONT = range(3)


def empty_world(wind: int = 0, **kwargs: object) -> World:
    """A round with no targets and calm, steady wind: tests place what they need."""
    world = World(rng=random.Random(1), **kwargs)  # type: ignore[arg-type]
    world.lanes = [[] for _ in LANES]
    world.until_spawn = [1e9 for _ in LANES]
    world.wind.value, world.wind.timer = wind, 1e9
    return world


def place(world: World, lane: int, x: float, colour: str = "red") -> Target:
    target = Target(x, colour, phase=0.0)
    world.lanes[lane].append(target)
    return target


def kind(world: World) -> str:
    """What the last shot did ("miss", "hit", "bullseye", "white")."""
    return world.shots[0].kind


def shoot(world: World, x: float, y: float) -> None:
    world.crosshair.x, world.crosshair.y = x, y
    world.gun.cooldown = 0
    world.step(0.0, fire=True)


# --- aiming and hitting -------------------------------------------------------------


def test_bullseye_doubles_and_body_hit_counts_once() -> None:
    world = empty_world()
    place(world, BACK, 300)
    place(world, BACK, 450)
    shoot(world, 300, LANES[BACK].y)
    assert kind(world) == "bullseye"
    assert world.score == 20
    shoot(world, 450 + 25, LANES[BACK].y)  # outer ring, same colour: chain x2
    assert kind(world) == "hit"
    assert world.score == 20 + 10 * 2


def test_hit_target_sinks_and_cannot_be_hit_again() -> None:
    world = empty_world()
    target = place(world, BACK, 300)
    shoot(world, 300, LANES[BACK].y)
    shoot(world, 300, LANES[BACK].y)
    assert kind(world) == "miss"
    world.step(1.0)
    assert target not in world.lanes[BACK]


def test_wind_shifts_far_lanes_more() -> None:
    world = empty_world(wind=3)
    assert world.landing_x(BACK) == WIDTH / 2 + 3 * LANES[BACK].drift
    assert LANES[BACK].drift > LANES[MIDDLE].drift > LANES[FRONT].drift > 0
    place(world, BACK, 300)
    shoot(world, 300, LANES[BACK].y)  # aimed dead centre, blown off the bullseye
    assert kind(world) == "hit"
    assert world.shots[0].x == 300 + 3 * LANES[BACK].drift


def test_aiming_into_the_wind_hits_the_bullseye() -> None:
    world = empty_world(wind=-4)
    place(world, BACK, 300)
    shoot(world, 300 + 4 * LANES[BACK].drift, LANES[BACK].y)
    assert kind(world) == "bullseye"


def test_strong_wind_carries_a_shot_clean_past_a_target() -> None:
    world = empty_world(wind=5)
    place(world, BACK, 300)
    shoot(world, 300 + 6, LANES[BACK].y)  # lands 36 px right: past the 30 px body
    assert kind(world) == "miss"


def test_calm_means_no_drift() -> None:
    world = empty_world(wind=0)
    assert all(world.landing_x(lane) == world.crosshair.x for lane in range(len(LANES)))


def test_front_lane_is_in_the_way_of_the_back() -> None:
    world = empty_world()
    behind = place(world, MIDDLE, 300, "yellow")
    front = place(world, FRONT, 300)
    world.lanes[MIDDLE][0].x = 300
    shoot(world, 300, LANES[FRONT].y - 10)  # both overlap here
    assert front.hit_at is not None and behind.hit_at is None


def test_cover_hides_the_lane_behind_it() -> None:
    world = empty_world()
    duck = place(world, MIDDLE, 300, "yellow")
    shoot(world, 300, LANES[MIDDLE].cover_y + 1)  # into the water below the duck
    assert kind(world) == "miss" and duck.hit_at is None


def test_ducks_turn_with_their_lane() -> None:
    world = empty_world()
    duck = place(world, MIDDLE, 300, "yellow")
    head_dx = DUCK.body[1][0]
    cx, _, _ = world.circle(MIDDLE, duck, DUCK.body[1])
    assert LANES[MIDDLE].direction == -1 and cx == 300 - head_dx


def test_curtains_hide_targets_the_wind_pushes_behind_them() -> None:
    world = empty_world(wind=5)
    place(world, BACK, WIDTH - CURTAIN_X + 10)
    shoot(world, WIDTH - CURTAIN_X - 20, LANES[BACK].y)
    assert kind(world) == "miss"


# --- scoring ------------------------------------------------------------------------


def test_same_colour_chain_multiplies_and_caps() -> None:
    world = empty_world()
    for n in range(MAX_CHAIN + 2):
        place(world, BACK, 100 + 70 * n, "blue")
    points = []
    for n in range(MAX_CHAIN + 2):
        shoot(world, 100 + 70 * n + 20, LANES[BACK].y)  # body, not bullseye
        points.append(world.shots[0].points)
    assert points == [10 * min(n + 1, MAX_CHAIN) for n in range(MAX_CHAIN + 2)]


def test_other_colour_or_miss_resets_the_chain() -> None:
    world = empty_world()
    place(world, BACK, 100, "blue")
    place(world, BACK, 200, "blue")
    place(world, BACK, 300, "red")
    shoot(world, 120, LANES[BACK].y)
    shoot(world, 220, LANES[BACK].y)
    assert world.multiplier == 2
    shoot(world, 320, LANES[BACK].y)
    assert world.multiplier == 1
    shoot(world, 500, LANES[BACK].y)  # empty air
    assert world.chain == 0


def test_shooting_white_costs_time_and_the_chain() -> None:
    world = empty_world()
    place(world, BACK, 100, "red")
    place(world, BACK, 300, WHITE)
    shoot(world, 100, LANES[BACK].y)
    shoot(world, 300, LANES[BACK].y)
    assert kind(world) == "white" and world.shots[0].points == 0
    assert world.time_left == world.duration - WHITE_PENALTY
    assert world.chain == 0


def test_round_ends_on_time_and_carries_the_total() -> None:
    world = empty_world(duration=10.0)
    place(world, BACK, 300)
    shoot(world, 300, LANES[BACK].y)
    for _ in range(round(10 / DT) + 2):
        world.step(DT)
    assert world.over and not world.passed
    following = world.next_round()
    assert (following.number, following.total, following.score) == (2, 20, 0)
    assert following.wind.limit == 2


def test_goals_grow_and_scale_with_round_length() -> None:
    assert goal(1, 45) < goal(2, 45) < goal(5, 45)
    assert goal(3, 30) < goal(3, 45) < goal(3, 60)


# --- gun, crosshair, wind ----------------------------------------------------------------


def test_clip_then_trigger_on_empty_reloads() -> None:
    world = empty_world()
    for _ in range(CLIP):
        shoot(world, 500, 100)
    assert world.gun.ammo == 0
    shoot(world, 500, 100)
    assert world.shots == [] and world.gun.reloading
    for _ in range(round(RELOAD_TIME / DT) + 1):
        world.step(DT)
    assert world.gun.ammo == CLIP


def test_reload_key_refills_a_part_used_clip() -> None:
    world = empty_world()
    shoot(world, 500, 100)
    world.step(DT, reload=True)
    shoot(world, 500, 100)
    assert world.shots == []  # can't fire while reloading
    for _ in range(round(RELOAD_TIME / DT) + 1):
        world.step(DT)
    assert world.gun.ammo == CLIP


def test_crosshair_ramps_up_stops_on_release_and_stays_in_the_stall() -> None:
    aim = Crosshair(x=300, y=200)
    aim.step(DT, 1, 0)
    assert aim.x == pytest.approx(300 + (AIM_START + 900 * DT) * DT)
    for _ in range(120):
        aim.step(DT, 1, -1)
    assert aim.x == WIDTH - CURTAIN_X and aim.y == AIM_TOP
    aim.step(DT, 0, 0)
    assert aim.held == 0
    x = aim.x
    aim.step(DT, -1, 0)
    assert x - aim.x < AIM_MAX * DT / 2  # a tap after release starts slow again


def test_gusts_are_announced_before_they_change_the_wind() -> None:
    wind = Wind(random.Random(3), limit=5)
    before = wind.value
    while not wind.warning:
        wind.step(DT)
    assert wind.value == before and wind.coming != before
    coming = wind.coming
    elapsed = 0.0
    while wind.warning:
        wind.step(DT)
        elapsed += DT
    assert wind.value == coming
    assert elapsed == pytest.approx(GUST_WARNING, abs=DT)


def test_wind_respects_the_round_limit() -> None:
    wind = Wind(random.Random(5), limit=2)
    seen = set()
    for _ in range(round(200 / DT)):
        wind.step(DT)
        seen.add(wind.value)
    assert seen <= {-2, -1, 1, 2, 0} and max(map(abs, seen)) == 2


def test_lanes_keep_flowing() -> None:
    world = World(rng=random.Random(2))
    for _ in range(round(30 / DT)):
        world.step(DT)
        for targets in world.lanes:
            assert 2 <= len(targets) <= 12


# --- winnable: a fair, imperfect bot clears the early rounds ----------------------------------


class Bot:
    """A middling player: picks a near target, aims at its bullseye into the wind with a
    personal wobble and a misjudged wind, waits a reaction time before pulling the
    trigger, avoids white."""

    def __init__(
        self,
        rng: random.Random,
        *,
        wobble: float = 8.0,
        reaction: float = 0.9,
        wind_error: float = 0.35,
    ):
        self.rng, self.wobble, self.reaction, self.wind_error = rng, wobble, reaction, wind_error
        self.judge = 1.0  # how much of the wind's drift the bot allows for on this target
        self.target: tuple[int, Target] | None = None
        self.error = (0.0, 0.0)
        self.settled = 0.0

    def act(self, world: World) -> dict[str, int | bool]:
        if world.gun.ammo == 0:
            return {"reload": True}
        if self.target is None or not self._usable(world, *self.target):
            self.target = self._pick(world)
            self.error = (self.rng.gauss(0, self.wobble), self.rng.gauss(0, self.wobble))
            self.judge = self.rng.uniform(1 - self.wind_error, 1 + self.wind_error)
            self.settled = 0.0
        if self.target is None:
            return {}
        index, target = self.target
        bx, by, _ = world.circle(index, target, LANES[index].shape.bullseye)
        aim_x = bx - self.judge * world.wind.value * LANES[index].drift + self.error[0]
        aim_y = by + self.error[1]
        dx, dy = aim_x - world.crosshair.x, aim_y - world.crosshair.y
        self.settled += DT
        step = 3.0
        return {
            "dx": 0 if abs(dx) < step else (1 if dx > 0 else -1),
            "dy": 0 if abs(dy) < step else (1 if dy > 0 else -1),
            "fire": self.settled >= self.reaction
            and abs(dx) < 2 * step
            and abs(dy) < 2 * step
            and not world.wind.warning,
        }

    def _usable(self, world: World, index: int, target: Target) -> bool:
        return target in world.lanes[index] and target.hit_at is None and 80 < target.x < 560

    def _pick(self, world: World) -> tuple[int, Target] | None:
        options = [
            (index, t)
            for index, targets in enumerate(world.lanes)
            for t in targets
            if t.colour != WHITE and self._usable(world, index, t)
        ]
        if not options:
            return None

        def cost(option: tuple[int, Target]) -> float:
            index, t = option
            far = abs(t.x - world.crosshair.x) + abs(LANES[index].y - world.crosshair.y)
            return far - (120 if t.colour == world.chain_colour else 0)

        return min(options, key=cost)


def play_round(number: int, seed: int, duration: float = 45.0) -> int:
    world = World(rng=random.Random(seed), number=number, duration=duration)
    bot = Bot(random.Random(seed + 1000))
    while not world.over:
        world.step(DT, **bot.act(world))  # type: ignore[arg-type]
    return world.score


@pytest.mark.parametrize("number", [1, 3, 5, 8])
def test_a_middling_player_clears_the_early_rounds(number: int) -> None:
    scores = [play_round(number, seed) for seed in range(4)]
    assert statistics.mean(scores) >= 1.15 * goal(number, 45), scores


def test_dragging_moves_the_sights_and_stops_at_the_curtain() -> None:
    world = empty_world()
    x, y = world.crosshair.x, world.crosshair.y
    world.step(DT, dragged=(10, -5))
    assert (world.crosshair.x, world.crosshair.y) == (x + 10 * DRAG, y - 5 * DRAG)
    world.step(DT, dragged=(5000, 0))
    assert world.crosshair.x == WIDTH - CURTAIN_X
