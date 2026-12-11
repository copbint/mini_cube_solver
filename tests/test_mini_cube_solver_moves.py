"""动作翻译和扫描几何：不连舵机，用贴纸模型校验。"""
import random

from src.cube_status_manager import (
    Pose,
    SCAN_BEFORE,
    SOLVED,
    apply_moves,
    is_solved,
    random_scramble,
    up_face_indexes,
)
from src.planner import plan
from tests import invert_moves


def test_tip_and_spin_match_the_mechanism():
    pose = Pose.identity()
    pose.apply_one("T", "1")
    # 前面倒到底面，原来的上面变成前面，原来的后面变成上面
    assert pose.face_on("D") == "F"
    assert pose.face_on("F") == "U"
    assert pose.face_on("U") == "B"
    assert pose.face_on("L") == "L"
    pose = Pose.identity()
    pose.apply_one("S", "1")
    assert pose.face_on("F") == "L"
    assert pose.face_on("U") == "U"
    assert pose.bottom_logical_angle == 90


def test_scan_sees_every_sticker_once_and_leaves_holder_at_90():
    pose = Pose.identity()
    faces = []
    for seq in SCAN_BEFORE:
        pose.apply_seq(seq)
        faces.append(up_face_indexes(pose.m))
    assert len(faces) == 6
    flat = [i for face in faces for i in face]
    assert sorted(flat) == list(range(54))
    assert pose.bottom_logical_angle == 90
    # 拍完时：最初的上面在左侧，最初的右面在底面，最初的左面朝上
    assert pose.face_on("L") == "U"
    assert pose.face_on("D") == "R"
    assert pose.face_on("U") == "L"


def test_layer_turn_is_the_face_on_the_bottom():
    pose = Pose.identity(apply_moves(SOLVED, ["R1"]))
    # 还没扫描时底面就是 D，不是 R。先走到扫描结束的朝向，R 面才在底下。
    for seq in SCAN_BEFORE:
        pose.apply_seq(seq)
    assert pose.face_on("D") == "R"
    before = pose.state
    pose.apply_one("W", "3")
    assert is_solved(pose.state)
    assert pose.state != before
    assert pose.face_on("D") == "R"


def test_plan_inverts_scrambles():
    for seed in range(12):
        scramble = random_scramble(16, random.Random(seed))
        state = apply_moves(SOLVED, scramble)
        pose = Pose.identity(state)
        for seq in SCAN_BEFORE:
            pose.apply_seq(seq)
        steps = plan(invert_moves(scramble), pose)
        for _, seq in steps:
            pose.apply_seq(seq)
        assert is_solved(pose.state), seed
        assert pose.bottom_logical_angle == 0
