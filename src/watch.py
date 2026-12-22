"""检测托盘中的魔方和画面静止状态。"""
from __future__ import annotations

import time

import cv2
import numpy as np

from src.vision_io import cell_pitch, check_roi


def _crop_center(frame: np.ndarray) -> np.ndarray:
    h, w = frame.shape[:2]
    x0, y0 = int(w * 0.28), int(h * 0.22)
    x1, y1 = max(x0 + 1, int(w * 0.72)), max(y0 + 1, int(h * 0.78))
    return frame[y0:y1, x0:x1]


def _has_seam(patch: np.ndarray) -> bool:
    # 沿每一行找最明显的颜色跳变，同色块间的阴影或高光也算接缝。
    smooth = cv2.blur(patch, (5, 5))
    step = max(1, patch.shape[1] // 10)
    diff = cv2.absdiff(smooth[:, step:], smooth[:, :-step])
    return np.median(diff.max(axis=(1, 2))) >= 12


def cube_present(frame: np.ndarray, points: list) -> bool:
    check_roi(frame, points)
    grid = np.array(points, dtype=int).reshape(3, 3, 2)
    radius = max(2, int(cell_pitch(points) / 5))

    def patch(x, y):
        return frame[max(0, y - radius):y + radius, max(0, x - radius):x + radius]

    # 色块中心应足够亮，且各颜色通道的波动都很小。
    uniform = 0
    for x, y in grid.reshape(-1, 2):
        mean, std = cv2.meanStdDev(patch(x, y))
        if mean.max() > 60 and std.max() < 12:
            uniform += 1
    if uniform < 7:
        return False

    # 在相邻中心的中点附近找接缝，横、纵方向各有六处。
    for vertical in (False, True):
        rows = grid.swapaxes(0, 1) if vertical else grid
        midpoints = (rows[:, :-1] + rows[:, 1:]) // 2
        seams = 0
        for x, y in midpoints.reshape(-1, 2):
            area = patch(x, y)
            if _has_seam(cv2.transpose(area) if vertical else area):
                seams += 1
        if seams < 4:
            return False
    return True


class Stillness:
    def __init__(self):
        self.prev = None
        self.since: float | None = None

    def update(self, frame: np.ndarray, threshold: float) -> tuple[bool, float]:
        gray = cv2.cvtColor(_crop_center(frame), cv2.COLOR_BGR2GRAY)
        small = cv2.resize(gray, (80, 60))
        if self.prev is None or self.prev.shape != small.shape:
            self.prev = small
            self.since = None
            return False, 0.0
        diff = float(np.mean(cv2.absdiff(small, self.prev)))
        self.prev = small
        now = time.monotonic()
        if diff <= threshold:
            if self.since is None:
                self.since = now
            return True, now - self.since
        self.since = None
        return False, 0.0
