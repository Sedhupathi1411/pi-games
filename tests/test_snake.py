import random
from collections import deque

from pigames.games.snake import COLS, Board


def board(*body: tuple[int, int], direction: tuple[int, int] = (1, 0)) -> Board:
    b = Board(rng=random.Random(0), body=deque(body), direction=direction, queued=direction)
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
