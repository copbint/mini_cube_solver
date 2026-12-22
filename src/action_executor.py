"""把 T/S/W 动作串变成两次舵机移动。一次只动一个舵机。"""
from __future__ import annotations

from src.calib import Calib
from src.errors import RobotError
from src.cube_status_manager import DELTA

class ActionExecutor:
    def __init__(self, servo, calib: Calib, pause):
        self.servo = servo
        self.calib = calib
        self.pause = pause  # pause(seconds)，等待时由调用方刷新界面
        self.bottom_logical_angle = 0
        self.cover: str | None = None

    def goto_cover(self, name: str) -> None:
        if self.cover == name:
            return
        motion = "tip" if name == "tip" else "cover"
        speed = self.calib.speed[motion]
        angle = float(self.calib.top[name])
        self.cover = None
        self.servo.move("t", angle, speed)
        self.pause(self.calib.wait_after_move_seconds[motion])
        self.cover = name

    def bottom_to(self, bottom_logical_angle: int, overshoot: bool) -> None:
        dst = self.calib.bottom_deg(bottom_logical_angle)
        cur = self.servo.position("b")
        motion = "twist" if overshoot else "spin"
        speed = self.calib.speed[motion]
        if overshoot and abs(dst - cur) >= 1.0:
            sign = 1.0 if dst > cur else -1.0
            extra = min(270.0, max(0.0, dst + sign * float(self.calib.bottom["overshoot"])))
            self.servo.move("b", extra, speed)
            self.pause(self.calib.wait_after_move_seconds["twist"])
        self.servo.move("b", dst, speed)
        self.pause(self.calib.wait_after_move_seconds[motion])
        self.bottom_logical_angle = bottom_logical_angle

    def run(self, seq: str, on_atom=None, *, on_step_start=None, on_motion=None) -> None:
        """执行动作串。on_atom(kind, arg) 在每一个翻转或一次托盘转动完成后调用。

        on_step_start(offset) 在每条双字符指令开始前调用。
        on_motion(kind, arg, seconds) 在魔方实际开始运动时通知界面。
        """
        for i in range(0, len(seq), 2):
            kind, arg = seq[i], seq[i + 1]
            if on_step_start:
                on_step_start(i)
            if kind == "T":
                for _ in range(int(arg)):
                    if on_motion:
                        travel = abs(self.calib.top["tip"] - self.servo.position("t"))
                        on_motion("T", "1", travel / self.calib.speed["tip"])
                    self.goto_cover("tip")
                    if on_atom:
                        on_atom("T", "1")
                    self.goto_cover("read")  # 每翻一次就退回，方便再次翻转或拍照。
            elif kind in ("S", "W"):
                if arg not in DELTA:
                    raise RobotError("动作序列损坏", f"无法执行 {kind}{arg}")
                target = self.bottom_logical_angle + DELTA[arg]
                if target not in (-90, 0, 90):
                    raise RobotError("托盘角度超出范围", "动作和当前托盘位置对不上，已停止")
                twist = kind == "W"
                self.goto_cover("close" if twist else "open")
                if on_motion:
                    travel = abs(self.calib.bottom_deg(target) - self.calib.bottom_deg(self.bottom_logical_angle))
                    on_motion(kind, arg, travel / self.calib.speed["twist" if twist else "spin"])
                self.bottom_to(target, overshoot=twist)
                if twist:
                    self.goto_cover("open")
                if on_atom:
                    on_atom(kind, arg)
            else:
                raise RobotError("动作序列损坏", f"无法执行 {kind}{arg}")
