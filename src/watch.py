"""检测托盘中的魔方和画面静止状态。"""
from __future__ import annotations

import time

import cv2
import numpy as np

from src.vision_io import sample_bgr


def _crop_center(frame: np.ndarray) -> np.ndarray:
    h, w = frame.shape[:2]
    x0, y0 = int(w * 0.28), int(h * 0.22)
    x1, y1 = max(x0 + 1, int(w * 0.72)), max(y0 + 1, int(h * 0.78))
    return frame[y0:y1, x0:x1]


def cube_present(frame: np.ndarray, points: list) -> bool:
    # 空托盘周围可能有鲜艳的背景，要求至少七个色块位置也足够亮。
    colors = sample_bgr(frame, points)
    if sum(max(color) > 60 for color in colors) < 7:
        return False
    roi = _crop_center(frame)
    if roi.size == 0:
        return False
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    s = hsv[:, :, 1].astype(np.int16)
    v = hsv[:, :, 2].astype(np.int16)
    sat_frac = float(((s > 80) & (v > 60)).mean())
    if sat_frac >= 0.45:
        return True
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    return float(v.mean()) >= 140.0 and float(gray.std()) >= 12.0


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
