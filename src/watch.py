"""放进托盘的检测：空托盘是暗腔，魔方是亮且饱和的色块面。

旧判据只看亮度标准差，空托盘自身的纹理（~26）就能过线（阈值 12），导致没放魔方也开扫。
现判据：高饱和像素占比，或「够亮且够花」（覆盖白面朝上的情况）。
"""
from __future__ import annotations

import time

import cv2
import numpy as np


def _crop_center(frame: np.ndarray) -> np.ndarray:
    h, w = frame.shape[:2]
    x0, y0 = int(w * 0.28), int(h * 0.22)
    x1, y1 = max(x0 + 1, int(w * 0.72)), max(y0 + 1, int(h * 0.78))
    return frame[y0:y1, x0:x1]


def cube_present(frame: np.ndarray) -> bool:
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
