"""在摄像头画面上标定 9 个贴纸采样点。"""
import argparse

import cv2
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget

from src.errors import RobotError
from src.vision_io import open_camera, read_frame, sample_boxes


def roi_yaml(points):
    return "  roi:\n" + "\n".join(f"    - [{x}, {y}]" for x, y in points)


def _click_roi(cap) -> None:
    app = QApplication.instance() or QApplication([])
    dialog = QDialog()
    dialog.setWindowTitle("摄像头标定")
    points: list[list[int]] = []
    copy_button = QPushButton("复制采样点")
    copy_button.setEnabled(False)
    copy_button.clicked.connect(dialog.accept)
    reset = QPushButton("重新选点")
    reset.setEnabled(False)

    def clear_points():
        points.clear()
        reset.setEnabled(False)
        copy_button.setEnabled(False)

    reset.clicked.connect(clear_points)

    class Preview(QWidget):
        frame = QPixmap()
        hover = None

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

        def image_point(self, event):
            if len(points) == 9 or self.frame.isNull():
                return
            rect = self.image_rect()
            pos = event.position().toPoint()
            if not rect.contains(pos):
                return
            x = (pos.x() - rect.left()) * self.frame.width() // rect.width()
            y = (pos.y() - rect.top()) * self.frame.height() // rect.height()
            return [x, y]

        def mouseMoveEvent(self, event):
            self.hover = self.image_point(event)

        def leaveEvent(self, event):
            self.hover = None

        def mousePressEvent(self, event):
            point = self.image_point(event)
            if event.button() != Qt.MouseButton.LeftButton or point is None:
                return
            points.append(point)
            self.hover = None
            reset.setEnabled(True)
            copy_button.setEnabled(len(points) == 9)

    preview = Preview()
    preview.setMouseTracking(True)
    preview.setCursor(Qt.CursorShape.CrossCursor)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("请手动将翻转盖调至拍照位，再依次点击 9 个色块中心。"))
    layout.addWidget(preview, 1)
    buttons = QHBoxLayout()
    buttons.addWidget(reset)
    buttons.addWidget(copy_button)
    layout.addLayout(buttons)
    dialog.resize(900, 700)
    dialog.show()
    while dialog.isVisible():
        frame = read_frame(cap)
        view = frame.copy()
        for i, (left, top, right, bottom) in enumerate(sample_boxes(frame, points, preview.hover)):
            if i == len(points):
                cv2.rectangle(view, (left, top), (right, bottom), (255, 240, 0), 3)
                continue
            x, y = points[i]
            yellow = (0, 220, 255)
            cv2.rectangle(view, (left, top), (right, bottom), yellow, 3)
            cv2.circle(view, (x, y), 8, (0, 0, 0), -1)
            cv2.circle(view, (x, y), 6, yellow, -1)
            cv2.putText(view, str(i + 1), (x + 10, y - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.9, yellow, 2)
        h, w = view.shape[:2]
        image = QImage(view.data, w, h, view.strides[0], QImage.Format.Format_BGR888)
        preview.frame = QPixmap.fromImage(image)
        preview.update()
        app.processEvents()
    if dialog.result() != QDialog.DialogCode.Accepted:
        return
    app.clipboard().setText(roi_yaml(points))
    QMessageBox.information(dialog, "已复制", "请在对应配置文件中替换 camera 下的整个 roi 字段（含缩进）。")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="手动调好拍照位后，标定摄像头的 9 个采样点")
    parser.add_argument("--camera", default="SHUNCCM", help="摄像头名称，默认 SHUNCCM")
    args = parser.parse_args(argv)
    try:
        cap = open_camera(args.camera)
        try:
            _click_roi(cap)
        finally:
            cap.release()
    except RobotError as err:
        parser.exit(1, f"{err.title}。{err.hint}\n")
    except OSError as err:
        parser.exit(1, f"{err}\n")


if __name__ == "__main__":
    main()
