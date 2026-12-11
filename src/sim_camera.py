from __future__ import annotations

import cv2
import numpy as np

from src.cube_status_manager import up_face_indexes

# 和演示界面的默认配色一致（BGR）
LETTER_BGR = {
    "U": (240, 240, 240),
    "R": (40, 40, 220),
    "F": (60, 180, 40),
    "D": (40, 220, 240),
    "L": (20, 130, 255),
    "B": (200, 90, 20),
}


class SimCamera:
    def __init__(self):
        self.pose = None  # 有魔方时指向当前 Pose，取走后是 None
        self.width = 1280
        self.height = 720
        self.cell_size = 128
        pitch = self.cell_size + 8
        self.roi = [[504 + col * pitch, 222 + row * pitch] for row in range(3) for col in range(3)]

    def read(self) -> np.ndarray:
        frame = np.full((self.height, self.width, 3), (32, 30, 28), np.uint8)
        if self.pose is None: # 无魔方，返回一个暗的空托盘
            return frame
        # 有魔方，画出朝上的 9 个色块
        size = self.cell_size
        for (cx, cy), idx in zip(self.roi, up_face_indexes(self.pose.m)):
            x, y = cx - size // 2, cy - size // 2
            color = LETTER_BGR[self.pose.state[idx]]
            cv2.rectangle(frame, (x, y), (x + size, y + size), color, -1)
            cv2.rectangle(frame, (x, y), (x + size, y + size), (16, 16, 16), 3)
        return frame

    def close(self) -> None:
        return None
