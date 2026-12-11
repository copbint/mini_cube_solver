"""Helpers shared by the tests."""


def invert_moves(moves: list[str]) -> list[str]:
    inverse = {"1": "3", "2": "2", "3": "1"}
    return [face + inverse[turn] for face, turn in reversed(moves)]
