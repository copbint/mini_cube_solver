import random

import cv2
import numpy as np

from src.cube_status_manager import SOLVED, apply_moves, random_scramble
from src.vision import classify

# OpenCV 8 位 Lab 下的大致颜色，红橙、白黄故意取得比较接近
PALETTE = {
    "U": (235, 128, 132),  # 白
    "R": (120, 185, 160),  # 红
    "F": (150, 75, 170),  # 绿
    "D": (220, 122, 195),  # 黄
    "L": (150, 170, 180),  # 橙
    "B": (90, 140, 80),  # 蓝
}


def synth_samples(state, rng, noise=7.0):
    out = np.zeros((54, 3))
    for i, c in enumerate(state):
        light = rng.uniform(-15, 15)  # 亮度不均
        out[i] = np.array(PALETTE[c]) + [light, 0, 0] + rng.normal(0, noise, 3)
    return out


def lab_to_bgr(samples):
    lab = samples.clip(0, 255).astype(np.uint8).reshape(1, -1, 3)
    return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR).reshape(-1, 3)


def test_classify_recovers_random_states():
    rng = np.random.default_rng(0)
    for seed in range(30):
        state = apply_moves(SOLVED, random_scramble(25, random.Random(seed)))
        result = classify(lab_to_bgr(synth_samples(state, rng)))
        assert result.error is None
        assert result.state == state


def test_classify_repairs_single_misread():
    rng = np.random.default_rng(1)
    state = apply_moves(SOLVED, random_scramble(25, random.Random(7)))
    samples = synth_samples(state, rng, noise=3)
    # 把一个红色贴纸和一个橙色贴纸的读数改成两者中间值，模拟反光
    r = next(i for i, c in enumerate(state) if c == "R" and i % 9 != 4)
    o = next(i for i, c in enumerate(state) if c == "L" and i % 9 != 4)
    mid = (np.array(PALETTE["R"]) + np.array(PALETTE["L"])) / 2
    samples[r] = mid + [0, 2, -2]
    samples[o] = mid + [0, -2, 2]
    result = classify(lab_to_bgr(samples))
    assert result.error is None
    assert result.state == state
