"""在摄像头画面上标定 9 个贴纸采样点。"""
import argparse
import time
from contextlib import ExitStack

import cv2
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from src.action_executor import ActionExecutor
from src.calib import PATH, Calib
from src.errors import RobotError
from src.link import SerialLink
from src.servo import LinkServo
from src.vision_io import open_camera, read_frame, sample_boxes


def _click_roi(cap, calib: Calib) -> None:
    app = QApplication.instance() or QApplication([])
    dialog = QDialog()
    dialog.setWindowTitle("摄像头标定")
    points: list[list[int]] = []
    save = QPushButton("保存")
    save.setEnabled(False)
    save.clicked.connect(dialog.accept)
    reset = QPushButton("重新选点")
    reset.setEnabled(False)

    def clear_points():
        points.clear()
        reset.setEnabled(False)
        save.setEnabled(False)

    reset.clicked.connect(clear_points)

    class Preview(QWidget):
        frame = QPixmap()

        def image_rect(self):
            size = self.frame.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
            rect = QRect(QPoint(0, 0), size)
            rect.moveCenter(self.rect().center())
            return rect

        def paintEvent(self, event):
            if not self.frame.isNull():
                painter = QPainter(self)
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                painter.drawPixmap(self.image_rect(), self.frame)

        def mousePressEvent(self, event):
            if event.button() != Qt.MouseButton.LeftButton or len(points) == 9 or self.frame.isNull():
                return
            rect = self.image_rect()
            pos = event.position().toPoint()
            if not rect.contains(pos):
                return
            x = (pos.x() - rect.left()) * self.frame.width() // rect.width()
            y = (pos.y() - rect.top()) * self.frame.height() // rect.height()
            points.append([x, y])
            reset.setEnabled(True)
            save.setEnabled(len(points) == 9)

    preview = Preview()
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("依次点击 9 个色块中心。"))
    layout.addWidget(preview, 1)
    buttons = QHBoxLayout()
    buttons.addWidget(reset)
    buttons.addWidget(save)
    layout.addLayout(buttons)
    dialog.resize(900, 700)
    dialog.show()
    while dialog.isVisible():
        frame = read_frame(cap)
        view = frame.copy()
        boxes = sample_boxes(frame, points)
        for i, ((x, y), (left, top, right, bottom)) in enumerate(zip(points, boxes)):
            cv2.rectangle(view, (left, top), (right, bottom), (0, 220, 255), 2)
            cv2.putText(view, str(i + 1), (x + 8, y - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 220, 255), 2)
        h, w = view.shape[:2]
        image = QImage(view.data, w, h, view.strides[0], QImage.Format.Format_BGR888)
        preview.frame = QPixmap.fromImage(image)
        preview.update()
        app.processEvents()
    if dialog.result() != QDialog.DialogCode.Accepted:
        return
    calib.camera.roi = points
    calib.save()
    print(f"已写入 {PATH}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="标定摄像头的 9 个采样点")
    parser.add_argument("--port", help="Arduino 串口，如 COM5；缺省自动探测")
    args = parser.parse_args(argv)

    calib = Calib.load()
    if not calib.confirmed:
        parser.exit(1, "请先完成舵机角度标定，并将 confirmed 设为 true。\n")

    try:
        with ExitStack() as cleanup:
            cap = open_camera(calib.camera)
            cleanup.callback(cap.release)
            link = SerialLink(args.port)
            cleanup.callback(link.close)
            link.open()
            servo = LinkServo(link)
            servo.ping()
            cleanup.callback(servo.detach)
            servo.attach_top(calib.top["open"])
            ActionExecutor(servo, calib, time.sleep).goto_cover("read")
            _click_roi(cap, calib)
    except RobotError as err:
        parser.exit(1, f"{err.title}。{err.hint}\n")
    except OSError as err:
        parser.exit(1, f"{err}\n")


if __name__ == "__main__":
    main()
