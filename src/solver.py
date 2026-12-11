"""用 RubikTwoPhase 求解魔方。"""
from __future__ import annotations

from pathlib import Path

from .cube_status_manager import SOLVED, apply_moves, is_solved, verify

TABLE_DIR = Path(__file__).resolve().parent.parent / "data" / "twophase"

def solve(state: str, max_length: int = 20, timeout: float = 2.0) -> list[str]:
    """返回把 state 还原的动作列表（RubikTwoPhase 数字记法，如 F1 F2 F3）。"""
    if state == SOLVED:
        return []
    err = verify(state)
    if err:
        raise ValueError(f"魔方状态不合法: {err}")
    import twophase.defs as defs

    # 求解器在导入时加载查找表，因此要先设置目录。
    defs.FOLDER = str(TABLE_DIR)
    TABLE_DIR.parent.mkdir(parents=True, exist_ok=True)
    import twophase.solver as tp

    result = tp.solve(state, max_length, timeout)
    if result.startswith("Error"):
        raise ValueError(result)
    moves = result.partition("(")[0].split()
    if not is_solved(apply_moves(state, moves)):
        raise RuntimeError(f"求解器返回的解法无效: {result}")
    return moves
