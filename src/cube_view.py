"""按机器人坐标投影 54 张贴纸，插值只用于显示。"""
import time

import cv2
import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from scipy.spatial.transform import Rotation

from .cube_status_manager import DELTA, FACELETS


# 每张贴纸的四角用所在面的两个切向量展开。
POSITIONS, NORMALS = np.array(FACELETS).transpose(1, 0, 2)
CORNERS = []
for pos, normal in FACELETS:
    u, v = np.eye(3)[np.array(normal) == 0]
    CORNERS.append(pos + np.array(normal) / 2 + np.array([-u - v, u - v, u + v, v - u]) / 2)
CORNERS = np.array(CORNERS)

# 从右前方俯视，屏幕坐标的 y 轴朝下。
VIEW = Rotation.from_euler("yx", [-36, 26], degrees=True).as_matrix()


def geometry(orientation, kind="", arg="1", progress=0.0):
    corners = CORNERS @ orientation.T
    normals = NORMALS.astype(float) @ orientation.T
    moving = np.ones(54, dtype=bool)
    if kind:
        if kind == "W":
            moving = (POSITIONS @ orientation.T)[:, 1] == -1
        axis = "x" if kind == "T" else "y"
        rot = Rotation.from_euler(axis, DELTA[arg] * progress, degrees=True).as_matrix()
        corners[moving] = corners[moving] @ rot.T
        normals[moving] = normals[moving] @ rot.T
    return corners, normals, moving


def draw_cube(painter: QPainter, dashboard) -> None:
    kind, arg, progress = "", "1", 0.0
    if dashboard.motion:
        kind, arg, start, seconds = dashboard.motion
        progress = min(1.0, (time.monotonic() - start) / max(seconds, 0.001))
    corners, normals, moving = geometry(dashboard.orientation, kind, arg, progress)
    screen = (corners @ VIEW.T)[:, :, :2] * (94, -94) + (410, 303)
    visible = (normals @ VIEW[2]) > 0.001

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(18, 20, 24), 5)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    # 俯视时先画底层，再画上两层。深色底板填补拧动时露出的切面。
    for layer in (moving, ~moving):
        if not layer.any():
            continue
        hull = cv2.convexHull(screen[layer].reshape(-1, 2).astype(np.float32))
        painter.setBrush(pen.color())
        painter.drawPolygon(QPolygonF([QPointF(*p) for p in hull[:, 0]]))
        for i in np.flatnonzero(layer & visible):
            color = dashboard.colors[dashboard.state[i]][::-1]
            light = min(1.0, 0.86 + normals[i] @ (-0.10, 0.14, 0.06))
            painter.setBrush(QColor(*(int(c * light) for c in color)))
            painter.drawPolygon(QPolygonF([QPointF(*p) for p in screen[i]]))
    painter.restore()
