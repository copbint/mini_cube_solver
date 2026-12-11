"""颜色识别。

可靠性的关键设计：
1. 取样在 src.vision_io，这里只做 54 色的归类。
2. 带约束的聚类：每种颜色正好 9 块，中心块决定颜色归属，用匈牙利算法做全局最优分配。
3. 分配结果再做魔方合法性校验，不合法时在最可疑的贴纸之间尝试交换修正。
"""
from __future__ import annotations

import itertools

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

from .cube_status_manager import FACES, verify

CENTER_IDX = [i * 9 + 4 for i in range(6)]
L_WEIGHT = 0.6  # 降低亮度分量权重，减小光照不均的影响


class ColorResult:
    def __init__(self, state: str, labels: np.ndarray, cost: np.ndarray, means: np.ndarray, error: str | None):
        self.state = state
        self.labels = labels  # 每个贴纸的颜色编号（0..5 对应 URFDLB 的中心）
        self.cost = cost  # 54 x 6 距离矩阵
        self.means = means  # 6 种颜色的 Lab 均值
        self.error = error

    def display_bgr(self) -> list[tuple[int, int, int]]:
        lab = self.means.clip(0, 255).astype(np.uint8).reshape(1, 6, 3)
        bgr = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR).reshape(6, 3)
        return [tuple(int(v) for v in c) for c in bgr]


def classify(bgrs: list[np.ndarray] | np.ndarray, max_swaps: int = 400) -> ColorResult:
    """bgrs: 54 x 3 的 BGR 颜色，按逻辑贴纸编号排列。"""
    arr = np.array(bgrs, np.uint8).reshape(1, -1, 3)
    weighted_lab = cv2.cvtColor(arr, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float64)
    weighted_lab[:, 0] *= L_WEIGHT # 把 Lab 的亮度分量 L 乘以一个系数。这样，同一种颜色的贴纸即使因为光照有些明暗差异，计算颜色距离时受亮度的影响也会小一些。
    means = weighted_lab[CENTER_IDX].copy()
    labels = None
    big = 1e6
    for _ in range(10):
        cost = np.linalg.norm(weighted_lab[:, None, :] - means[None, :, :], axis=2)  # 54 x 6
        for k, c in enumerate(CENTER_IDX):
            cost[c, :] = big
            cost[c, k] = 0
        _, cols = linear_sum_assignment(np.repeat(cost, 9, axis=1))
        new_labels = cols // 9
        if labels is not None and np.array_equal(new_labels, labels):
            break
        labels = new_labels
        means = np.array([weighted_lab[labels == k].mean(axis=0) for k in range(6)])
    cost = np.linalg.norm(weighted_lab[:, None, :] - means[None, :, :], axis=2)

    def to_state(lb):
        return "".join(FACES[k] for k in lb)

    state = to_state(labels)
    err = verify(state)
    if err:
        # 在两种颜色之间交换一对贴纸，按代价增量从小到大尝试
        swaps = []
        for i, j in itertools.combinations(range(54), 2):
            a, b = labels[i], labels[j]
            if a == b or i in CENTER_IDX or j in CENTER_IDX:
                continue
            swaps.append((cost[i, b] + cost[j, a] - cost[i, a] - cost[j, b], i, j))
        swaps.sort()
        for _, i, j in swaps[:max_swaps]:
            lb = labels.copy()
            lb[i], lb[j] = lb[j], lb[i]
            s = to_state(lb)
            if verify(s) is None:
                labels, state, err = lb, s, None
                break
    raw_means = means.copy()
    raw_means[:, 0] /= L_WEIGHT
    return ColorResult(state, labels, cost, raw_means, err)
