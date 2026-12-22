import numpy as np

from src.cube_status_manager import Pose, SOLVED, apply_moves
from src.cube_view import geometry


def test_animation_matches_robot_pose():
    pose = Pose.identity(apply_moves(SOLVED, ["R1", "U2", "L3"]))
    for kind, arg in ("T1", "T1", "S1", "W4", "S0", "S4", "W0", "S3", "W1", "W3"):
        start, _, _ = geometry(pose.m)
        middle, _, moving = geometry(pose.m, kind, arg, 0.5)
        assert moving.sum() == (21 if kind == "W" else 54)
        assert not np.allclose(start[moving], middle[moving])
        np.testing.assert_allclose(start[~moving], middle[~moving])

        # 用每张贴纸的空间中心比对颜色，拧动结束后贴纸编号会变化。
        end, _, _ = geometry(pose.m, kind, arg, 1.0)
        colors = dict(zip(map(tuple, np.rint(end.mean(axis=1) * 2)), pose.state))
        pose.apply_one(kind, arg)
        expected, _, _ = geometry(pose.m)
        assert "".join(colors[tuple(p)] for p in expected.mean(axis=1) * 2) == pose.state
