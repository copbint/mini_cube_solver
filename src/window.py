"""Qt 主线程显示大屏，机器人流程在工作线程中运行。"""
from __future__ import annotations

import time
from threading import Event, Thread

from PySide6.QtCore import QRect, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QFont, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from .dashboard import H, W, Dashboard
from .cube_view import draw_cube
from .session import run_session


class DashboardWindow(QWidget):
    changed = Signal(object)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("mini cube solver")
        self.changed.connect(self.set_dashboard)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)
        self.canvas: QPixmap | None = None

    """
    以changed为媒介，dashboard每次更新之后，都会回调这个函数，更新dashboard
    """
    @Slot(object)
    def set_dashboard(self, dashboard: Dashboard) -> None:
        self.dashboard = dashboard
        image = dashboard.render()
        rgb = QImage(image.tobytes(), W, H, W * 3, QImage.Format.Format_RGB888)
        self.canvas = QPixmap.fromImage(rgb)
        self.started, self.finished = dashboard.t_start, dashboard.t_end
        if self.started is not None and self.finished is None:
            self.timer.start(30 if dashboard.motion else 100)
        else:
            self.timer.stop()
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        if self.canvas is None:
            return
        scale = min(self.width() / W, self.height() / H)
        painter.translate((self.width() - W * scale) / 2, (self.height() - H * scale) / 2)
        painter.scale(scale, scale)
        painter.drawPixmap(0, 0, self.canvas)
        if self.dashboard.orientation is not None:
            draw_cube(painter, self.dashboard)
        if self.started is not None:
            elapsed = (self.finished or time.time()) - self.started
            font = QFont("Microsoft YaHei")
            font.setPixelSize(64)
            painter.setFont(font)
            painter.setPen(Qt.GlobalColor.white)
            painter.drawText(QRect(W - 320, 15, 290, 78), Qt.AlignmentFlag.AlignRight, f"{elapsed:.1f} s")


def run_window(*, port: str | None = None, seed: int | None = None, exposure: int | None = None) -> None:
    app = QApplication([])
    window = DashboardWindow()
    isClosedEvent = Event()

    worker = Thread(
        target=run_session, args=(window.changed.emit, isClosedEvent),
        kwargs={"port": port, "seed": seed, "exposure": exposure}, name="src",
    )
    window.showMaximized()
    worker.start()
    try:
        app.exec()
    finally:
        isClosedEvent.set()
        worker.join()
