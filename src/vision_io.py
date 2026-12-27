"""摄像头打开、色块取样。使用固定曝光和白平衡。"""
from __future__ import annotations

import cv2
import numpy as np
from cv2_enumerate_cameras import enumerate_cameras

from src.errors import RobotError


def camera_index(name: str) -> int:
    devices = list(enumerate_cameras(cv2.CAP_DSHOW))
    matches = [d.index for d in devices if d.name == name]
    if not matches:
        names = "、".join(d.name for d in devices) or "无"
        raise RobotError(f"找不到摄像头 {name}", f"请检查 USB 连接和 camera.name。当前设备：{names}")
    if len(matches) > 1:
        raise RobotError(f"有多个摄像头叫 {name}", "请拔掉其他同名摄像头后重试")
    return matches[0]


def open_camera(name: str, exposure: int | None = None):
    cap = cv2.VideoCapture(camera_index(name), cv2.CAP_DSHOW)
    if not cap.isOpened():
        raise RobotError(f"打不开摄像头 {name}", "请检查 USB 连接，并关闭占用摄像头的程序")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0)  # DirectShow：手动曝光
    if exposure is None:
        exposure = -6
    if not cap.set(cv2.CAP_PROP_EXPOSURE, exposure):
        print("警告：摄像头未接受手动曝光设置")
    cap.set(cv2.CAP_PROP_AUTO_WB, 0)
    cap.set(cv2.CAP_PROP_WB_TEMPERATURE, 4500)
    for _ in range(8):
        cap.read()
    print(f"摄像头曝光：设定 {exposure}，驱动回读 {cap.get(cv2.CAP_PROP_EXPOSURE)}")
    return cap


def read_frame(cap) -> np.ndarray:
    ok, frame = cap.read()
    if not ok or frame is None:
        raise RobotError("摄像头没有画面", "USB 摄像头读图失败，拔插后再试")
    return frame


def cell_pitch(roi: list[list[int]]) -> float:
    """中心点到最近相邻点的距离。"""
    c = np.array(roi[4], np.float64)
    return min(np.linalg.norm(c - roi[i]) for i in (1, 3, 5, 7))


def sample_boxes(frame: np.ndarray, roi: list[list[int]]):
    """返回采样方框的左右上下边界，包含边界像素。"""
    h, w = frame.shape[:2]
    radius = int(0.40 * cell_pitch(roi)) if len(roi) == 9 else 0
    for x, y in roi:
        x, y = int(x), int(y)
        yield max(0, x - radius), max(0, y - radius), min(w - 1, x + radius), min(h - 1, y + radius)


def check_roi(frame: np.ndarray, roi: list) -> None:
    if len(roi) != 9:
        raise RobotError("色块位置还没标定", "请参照指导完成标定")
    h, w = frame.shape[:2]
    if any(not (0 <= int(x) < w and 0 <= int(y) < h) for x, y in roi):
        raise RobotError("色块位置超出画面", "请重新标定")


def sample_bgr(frame: np.ndarray, roi: list) -> list[np.ndarray]:
    check_roi(frame, roi)
    out = []
    for left, top, right, bottom in sample_boxes(frame, roi):
        patch = frame[top:bottom + 1, left:right + 1]
        if patch.size == 0:
            raise RobotError("色块位置超出画面", "请重新标定")
        out.append(np.median(patch.reshape(-1, 3), axis=0))
    return out
