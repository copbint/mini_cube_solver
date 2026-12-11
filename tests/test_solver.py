import random

import pytest

from src import solver
from src.cube_status_manager import Pose, SOLVED, apply_moves, is_solved, random_scramble
from src.planner import plan
from tests import invert_moves


def test_solve_random():
    for seed in range(5):
        state = apply_moves(SOLVED, random_scramble(25, random.Random(seed)))
        moves = solver.solve(state)
        assert len(moves) <= 22
        assert all(len(move) == 2 and move[1] in "123" for move in moves)
        assert apply_moves(SOLVED, invert_moves(moves)) == state
        plan(moves, Pose.identity(state), require_solved=True)
        assert is_solved(apply_moves(state, moves))


def test_solve_rejects_invalid():
    s = list(SOLVED)
    s[8], s[9] = s[9], s[8]
    with pytest.raises(ValueError):
        solver.solve("".join(s))
