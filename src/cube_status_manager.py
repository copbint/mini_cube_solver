"""三阶魔方的贴纸状态、机器姿态和扫描坐标映射。

采用 Kociemba 标准的 54 位贴纸字符串，顺序为 U1..U9 R1..R9 F1..F9 D1..D9 L1..L9 B1..B9。
初始魔方状态坐标系的 x 指向 R，y 指向 U，z 指向 F。每个贴纸由所在小块坐标和外法线唯一确定。
"""
from __future__ import annotations

import random
from dataclasses import dataclass

import numpy as np

FACES = "URFDLB"
SOLVED = "".join(f * 9 for f in FACES)

FACE_NORMALS = {
    "U": (0, 1, 0),
    "R": (1, 0, 0),
    "F": (0, 0, 1),
    "D": (0, -1, 0),
    "L": (-1, 0, 0),
    "B": (0, 0, -1),
}
NORMAL_TO_FACE = {v: k for k, v in FACE_NORMALS.items()}


def _facelet_geometry(face: str, row: int, col: int) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """按 Kociemba 展开图的看法，返回 (小块坐标, 法线)。"""
    if face == "U":
        pos = (col - 1, 1, row - 1)
    elif face == "R":
        pos = (1, 1 - row, 1 - col)
    elif face == "F":
        pos = (col - 1, 1 - row, 1)
    elif face == "D":
        pos = (col - 1, -1, 1 - row)
    elif face == "L":
        pos = (-1, 1 - row, col - 1)
    else:  # B
        pos = (1 - col, 1 - row, -1)
    return pos, FACE_NORMALS[face]


FACELETS: list[tuple[tuple[int, int, int], tuple[int, int, int]]] = [
    _facelet_geometry(f, i // 3, i % 3) for f in FACES for i in range(9)
]
FACELET_INDEX = {g: i for i, g in enumerate(FACELETS)}


def rotation_matrix(axis: tuple[int, int, int], quarter_turns: int) -> np.ndarray:
    """绕坐标轴 axis 按右手定则旋转 quarter_turns * 90 度的整数矩阵。"""
    a = np.array(axis)
    k = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    q = quarter_turns % 4
    cos = [1, 0, -1, 0][q]
    sin = [0, 1, 0, -1][q]
    return (np.eye(3, dtype=int) + sin * k + (1 - cos) * (k @ k)).astype(int)


def _permutation(face_normal: tuple[int, int, int], quarter_turns: int) -> list[int]:
    """perm[dst] = src：转动后位置 dst 上的贴纸来自 src。"""
    nono_zero_idx = next(i for i, value in enumerate(face_normal) if value)
    m = rotation_matrix(face_normal, quarter_turns)
    perm = list(range(54))
    for src, (pos, sticker_normal) in enumerate(FACELETS):
        if pos[nono_zero_idx] != face_normal[nono_zero_idx]:  # 不是被转动的那一层
            continue
        new_pos = tuple(int(v) for v in m @ pos)
        new_normal = tuple(int(v) for v in m @ sticker_normal)
        perm[FACELET_INDEX[(new_pos, new_normal)]] = src
    return perm


def _build_move_tables() -> dict[str, list[int]]:
    tables: dict[str, list[int]] = {}
    for face, face_normal in FACE_NORMALS.items():
        # F1表示顺时针（从该面外侧看）转90度，等效于绕外法线转 -90 度
        tables[face + "1"] = _permutation(face_normal, -1)
        tables[face + "2"] = _permutation(face_normal, -2)
        tables[face + "3"] = _permutation(face_normal, 1)
    return tables


MOVE_TABLES = _build_move_tables()


def apply_move(state: str, move: str) -> str:
    perm = MOVE_TABLES[move]
    return "".join(state[perm[i]] for i in range(54))


def apply_moves(state: str, moves: list[str]) -> str:
    for m in moves:
        state = apply_move(state, m)
    return state


def random_scramble(length: int = 25, rng: random.Random | None = None) -> list[str]:
    rng = rng or random.Random()
    moves: list[str] = []
    axis = {"U": 0, "D": 0, "R": 1, "L": 1, "F": 2, "B": 2}
    while len(moves) < length:
        f = rng.choice(FACES)
        if moves and (moves[-1][0] == f or (len(moves) > 1 and axis[moves[-1][0]] == axis[f] == axis[moves[-2][0]])):
            continue
        moves.append(f + rng.choice("123"))
    return moves


def is_solved(state: str) -> bool:
    return all(len(set(state[i * 9:(i + 1) * 9])) == 1 for i in range(6))


def verify(state: str) -> str | None:
    """检查贴纸串是否是一个物理上可达的魔方状态，合法返回 None，否则返回错误信息。"""
    import twophase.cubie as cubie
    import twophase.face as face

    fc = face.FaceCube()
    err = fc.from_string(state)
    if err is not True:
        return str(err)
    s = fc.to_cubie_cube().verify()
    return None if s == cubie.CUBE_OK else str(s)


DELTA = {"1": 90, "3": -90, "0": 180, "4": -180}

# 拍 6 个面：先连续翻 3 次（上、后、下、前），再转托盘 90° 并翻一次，最后翻两次拍对面。
# 每项是拍照前的动作，第一张直接拍。
SCAN_BEFORE = ("", "T1", "T1", "T1", "S1T1", "T1T1")


def _as_int_matrix(m: np.ndarray) -> np.ndarray:
    return np.rint(m).astype(int)

def up_face_indexes(m: np.ndarray) -> list[int]:
    """
    把当前魔方状态坐标系中的 9 个采样点映射为初始魔方状态坐标系中的贴纸编号
    """
    out = []
    for k in range(9):
        row, col = divmod(k, 3)
        pos = np.array((col - 1, 1, row - 1))
        normal = np.array((0, 1, 0))
        bp = tuple(int(v) for v in np.rint(m.T @ pos))
        bn = tuple(int(v) for v in np.rint(m.T @ normal))
        out.append(FACELET_INDEX[(bp, bn)])
    return out


@dataclass
class Pose:
    """m 将初始魔方状态坐标转换为当前魔方状态坐标。

    bottom_logical_angle 记录托盘角度（-90/0/+90），state 按初始魔方状态坐标系记录 54 位贴纸。
    """

    m: np.ndarray
    bottom_logical_angle: int
    state: str

    @classmethod
    def identity(cls, state: str = SOLVED) -> "Pose":
        return cls(np.eye(3, dtype=int), 0, state)

    def copy(self) -> "Pose":
        return Pose(self.m.copy(), self.bottom_logical_angle, self.state)

    def face_on(self, physical: str) -> str:
        body_n = tuple(int(v) for v in self.m.T @ np.array(FACE_NORMALS[physical]))
        return NORMAL_TO_FACE[body_n]

    def apply_one(self, kind: str, arg: str) -> None:
        if kind == "T":
            for _ in range(int(arg)):
                self.m = _as_int_matrix(rotation_matrix((1, 0, 0), 1) @ self.m)
            return
        if kind == "S":
            delta = DELTA[arg]
            spin = rotation_matrix((0, 1, 0), delta // 90)
            self.m = _as_int_matrix(spin @ self.m)
            self.bottom_logical_angle += delta
            return
        if kind == "W":
            face = self.face_on("D")
            move = face + {"1": "1", "3": "3", "0": "2", "4": "2"}[arg]
            self.state = apply_move(self.state, move)
            self.bottom_logical_angle += DELTA[arg]
            return
        raise ValueError(f"未知动作 {kind}{arg}")

    def apply_seq(self, seq: str) -> None:
        if len(seq) % 2:
            raise ValueError(f"动作串长度不是偶数: {seq}")
        for i in range(0, len(seq), 2):
            self.apply_one(seq[i], seq[i + 1])


