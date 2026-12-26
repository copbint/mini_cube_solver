"""舵机执行端。MemoryServo 立刻到位，给测试用；LinkServo 走已经烧好的 Nano 协议。"""
from __future__ import annotations

import time

from src import protocol
from src.errors import OperatorStop, RobotError


class MemoryServo:
    """不花时间，把目标角度记下来。"""

    def __init__(self):
        self.pos = {"b": 135.0, "t": 135.0}
        self.attached = False
        self.halted = False
        self.log: list[tuple[str, float]] = []

    def attach(self, bottom_deg: float | None = None, top_deg: float | None = None) -> None:
        self.attached = True

    def detach(self) -> None:
        self.attached = False
        self.halted = False

    def stop(self) -> None:
        self.halted = True

    def clear_halt(self) -> None:
        self.halted = False

    def position(self, servo: str) -> float:
        return self.pos[servo]

    def move(self, servo: str, angle: float, speed: float) -> None:
        if self.halted:
            raise OperatorStop()
        if not self.attached:
            raise RobotError("舵机未上电", "开机自检没有完成夹紧")
        self.pos[servo] = float(angle)
        self.log.append((servo, round(float(angle), 1)))


class LinkServo:
    """通过 SerialLink 或 SimLink 执行舵机动作并等待完成。"""

    def __init__(self, link):
        self.link = link
        self.pos = {"b": 135.0, "t": 135.0}
        self.attached = False
        self.halted = False

    def _drain(self) -> list[tuple[str, dict]]:
        out = []
        for line in self.link.poll():
            parsed = protocol.parse_event(line)
            if parsed is None:
                continue
            kind, event = parsed
            if kind == "status":
                for name, servo in event.get("s", {}).items():
                    self.pos[name] = float(servo.get("pos", self.pos.get(name, 0)))
                    self.attached = self.attached or bool(servo.get("att"))
            out.append((kind, event))
        return out

    def ping(self) -> tuple[str, int]:
        self.link.send("PING")
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            for kind, event in self._drain():
                if kind == "pong":
                    fw = event.get("fw")
                    # 旧版固件的 pong 没有编号。
                    robot_id = event.get("id", 0 if fw == "0.1.0" else None)
                    if not fw or type(robot_id) is not int or not 0 <= robot_id <= 254:
                        raise RobotError("控制板编号异常", "请检查固件和机器人编号")
                    return fw, robot_id
            time.sleep(0.02)
        raise RobotError("控制板无应答", "检查 Nano 的 USB 线是否插紧，电脑是否认出 CH340")

    def attach(self, bottom_deg: float | None = None, top_deg: float | None = None) -> None:
        self.link.send(protocol.cmd_attach("t", True, top_deg=top_deg))
        self.attached = True
        time.sleep(2)
        self.link.send(protocol.cmd_attach("b", True, bottom_deg))
        time.sleep(0.05)
        self._drain()

    def detach(self) -> None:
        try:
            self.link.send(protocol.cmd_attach("all", False))
        except Exception:
            pass
        self.attached = False
        self.halted = False

    def stop(self) -> None:
        self.halted = True
        try:
            self.link.send(protocol.cmd_stop())
        except Exception:
            pass

    def clear_halt(self) -> None:
        self.halted = False

    def position(self, servo: str) -> float:
        self._drain()
        return self.pos[servo]

    def move(self, servo: str, angle: float, speed: float) -> None:
        if self.halted:
            raise OperatorStop()
        if not self.attached:
            raise RobotError("舵机未上电", "开机自检没有完成夹紧")
        # 长时间计算（如求解器首次建表）期间没人读串口，积压/溢出的旧事件会淹没本次移动的 done
        self.link.flush()
        start = self.pos[servo]
        self.link.send(protocol.cmd_move(servo, angle, speed))
        budget = abs(angle - start) / max(speed, 1.0) + 3.0
        deadline = time.monotonic() + budget
        while time.monotonic() < deadline:
            if self.halted:
                self.stop()
                raise OperatorStop()
            for kind, event in self._drain():
                if kind == "err":
                    raise RobotError("舵机拒绝动作", str(event.get("msg", "串口返回错误")))
                if kind == "done" and event.get("s") == servo:
                    self.pos[servo] = float(event.get("pos", angle))
                    return
            time.sleep(0.02)
        raise RobotError("舵机超时", "底部或顶部舵机没有到位。检查共地、舵机电源和诱骗线")
