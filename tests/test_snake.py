import random
from collections import deque

from pigames.games.snake.world import COLS, GOLD_EVERY, GOLD_POINTS, Board


def board(*body: tuple[int, int], direction: tuple[int, int] = (1, 0)) -> Board:
    b = Board(rng=random.Random(0), body=deque(body), direction=direction)
    b.food = (COLS - 1, 0)
    return b


def test_moves_forward() -> None:
    b = board((5, 5), (4, 5))
    b.step()
    assert list(b.body) == [(6, 5), (5, 5)]


def test_cannot_reverse_into_itself() -> None:
    b = board((5, 5), (4, 5))
    b.turn((-1, 0))
    b.step()
    assert b.body[0] == (6, 5)


def test_eating_grows_and_scores() -> None:
    b = board((5, 5))
    b.food = (6, 5)
    b.step()
    assert len(b.body) == 2
    assert b.score == 1
    assert b.food not in b.body


def test_wraps_around_walls() -> None:
    b = board((COLS - 1, 3))
    b.step()
    assert b.body[0] == (0, 3)


def test_biting_itself_ends_the_game() -> None:
    # a loop: head at (5,5) moving down into its own body at (5,6)
    b = board((5, 5), (4, 5), (4, 6), (5, 6), (6, 6), direction=(0, 1))
    b.step()
    assert not b.alive


def test_a_quick_u_turn_takes_both_turns() -> None:
    b = board((5, 5), (4, 5), (3, 5))
    b.turn((0, 1))
    b.turn((-1, 0))
    b.turn((0, 1))  # a third one is too much
    b.step()
    b.step()
    assert b.body[0] == (4, 6)
    assert not b.turns


def test_first_move_may_go_backwards() -> None:
    b = Board()
    tail = b.body[-1]
    b.begin((-1, 0))
    b.step()
    assert b.body[0] == (tail[0] - 1, tail[1])
    assert b.alive


def test_gold_food_scores_more_and_speed_grows() -> None:
    b = board((5, 5))
    slow = b.step_seconds
    for _ in range(GOLD_EVERY):
        x, y = b.body[0]
        b.food = (x + 1, y)
        b.step()
    assert b.events == ["gold"]
    assert b.score == GOLD_EVERY - 1 + GOLD_POINTS
    assert b.step_seconds < slow
