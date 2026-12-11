"""把 Kociemba 的面转动翻译成 src 的 T/S/W 动作串。

键是「当前该面所在的物理侧 + 转法」：1 顺时针 90°，2 转 180°，3 逆时针 90°。
表内的 R/S 数字是从下往上看：0 顺时针 180°，1 顺时针 90°，3 逆时针 90°，4 逆时针 180°。
选哪张表取决于托盘此刻停在 -90°、0° 还是 +90°。
"""
from __future__ import annotations

import numpy as np

from src.cube_status_manager import FACE_NORMALS, NORMAL_TO_FACE, Pose, is_solved
from src.errors import RobotError

# 托盘在 0°
_HOME = {
    "U1": "T2W1", "U2": "T2S3W0", "U3": "T2W3",
    "D1": "W1", "D2": "S3W0", "D3": "W3",
    "F1": "T1W1", "F2": "T1S3W0", "F3": "T1W3",
    "B1": "T3W1", "B2": "T3S3W0", "B3": "T3W3",
    "L1": "S1T1S3W1", "L2": "S1T1S4W0", "L3": "S1T1W3",
    "R1": "S3T1W1", "R2": "S3T1W0", "R3": "S3T1S1W3",
}
# 托盘在 +90°（从下往上看，相对正位顺时针 90°）
_CW = {
    "U1": "T2S3W1", "U2": "T2W4", "U3": "T2W3",
    "D1": "S3W1", "D2": "W4", "D3": "W3",
    "F1": "T1S3W1", "F2": "T1W4", "F3": "T1W3",
    "B1": "T3S3W1", "B2": "T3W4", "B3": "T3W3",
    "L1": "S3T3W1", "L2": "S3T3S3W0", "L3": "S3T3W3",
    "R1": "S3T1W1", "R2": "S3T1S3W0", "R3": "S3T1W3",
}
# 托盘在 -90°
_CCW = {
    "U1": "T2W1", "U2": "T2W0", "U3": "T2S1W3",
    "D1": "W1", "D2": "W0", "D3": "S1W3",
    "F1": "T1W1", "F2": "T1W0", "F3": "T1S1W3",
    "B1": "T3W1", "B2": "T3W0", "B3": "T3S1W3",
    "L1": "S1T1W1", "L2": "S1T1S3W0", "L3": "S1T1W3",
    "R1": "S1T3W1", "R2": "S1T3S3W0", "R3": "S1T3W3",
}
_TABLE = {0: _HOME, 90: _CW, -90: _CCW}


def transfer_to_current(pose: Pose, move: str) -> str:
    face, turn = move
    current_n = tuple(int(v) for v in pose.m @ np.array(FACE_NORMALS[face]))
    return NORMAL_TO_FACE[current_n] + turn


def plan(moves: list[str], pose: Pose, *, require_solved: bool = False) -> list[tuple[str, str]]:
    """返回 [(观众看到的那一步, 机器人动作串), ...]。最后可能多一项空标签，用来把托盘转回 0°。"""
    cursor = pose.copy()
    out: list[tuple[str, str]] = []
    for move in moves:
        if cursor.bottom_logical_angle not in _TABLE:
            raise ValueError(f"托盘角度 {cursor.bottom_logical_angle} 不在 -90/0/90")
        current_move = transfer_to_current(cursor, move) # move对应的是初始魔方状态，转换为当前魔方状态
        seq = _TABLE[cursor.bottom_logical_angle][current_move]
        out.append((move, seq))
        cursor.apply_seq(seq)
        if cursor.bottom_logical_angle not in _TABLE:
            raise ValueError(f"动作 {seq} 把托盘转到了 {cursor.bottom_logical_angle}")
    if require_solved and not is_solved(cursor.state):
        raise RobotError("动作规划失败", "规划的动作没有正确还原魔方")
    if cursor.bottom_logical_angle == -90:
        out.append(("", "S1"))
    elif cursor.bottom_logical_angle == 90:
        out.append(("", "S3"))
    return out


def join_plan(steps: list[tuple[str, str]]) -> str:
    return "".join(seq for _, seq in steps)
