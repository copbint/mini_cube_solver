import random

import twophase.cubie as cubie
from twophase.enums import Color

from tests import invert_moves

from src.cube_status_manager import (
    SOLVED,
    apply_moves,
    is_solved,
    random_scramble,
    verify,
)


def twophase_apply(moves):
    cc = cubie.CubieCube()
    for m in moves:
        n = int(m[1])
        for _ in range(n):
            cc.multiply(cubie.basicMoveCube[Color[m[0]]])
    return cc.to_facelet_cube().to_string()


def test_moves_match_kociemba_definition():
    rng = random.Random(1)
    for _ in range(50):
        sc = random_scramble(20, rng)
        assert apply_moves(SOLVED, sc) == twophase_apply(sc)


def test_basic_identities():
    assert apply_moves(SOLVED, ["R1", "U1", "R3", "U3"] * 6) == SOLVED
    for f in "URFDLB":
        assert apply_moves(SOLVED, [f + "1"] * 4) == SOLVED


def test_inverse_and_verify():
    sc = random_scramble(30, random.Random(2))
    st = apply_moves(SOLVED, sc)
    assert verify(st) is None
    assert is_solved(apply_moves(st, invert_moves(sc)))


def test_verify_rejects_twisted_corner():
    s = list(SOLVED)
    # 交换 URF 角块上的两个贴纸 = 单独扭转一个角，物理上不可能
    s[8], s[9] = s[9], s[8]
    assert verify("".join(s)) is not None
