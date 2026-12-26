"""链路层：SerialLink（真机串口）与 SimLink（模拟固件，无硬件时开发/测试面板用）。

两者接口一致：
    open() / close() / send(line) / poll() -> list[str]   # poll 返回新到达的 JSON 事件行
    connected 属性
"""
from __future__ import annotations

import json
import time
from collections import deque

from . import protocol


def list_ports() -> list[dict]:
    """枚举可用串口。"""
    from serial.tools import list_ports

    return [{"device": p.device, "description": p.description} for p in list_ports.comports()]


def auto_detect_port(ports: list[dict] | None = None) -> str | None:
    """自动挑一个口：优先 CH340/Arduino 描述，否则取第一个。"""
    if ports is None:
        ports = list_ports()
    if not ports:
        return None
    for p in ports:
        desc = (p["description"] or "").lower()
        if "ch340" in desc or "arduino" in desc or "cp210" in desc or "usb" in desc:
            return p["device"]
    return ports[0]["device"]


class SerialLink:
    """真机链路：pyserial 直连 Arduino Nano。"""

    name = "serial"

    def __init__(self, port: str | None = None, baud: int = 115200):
        self.port = port or auto_detect_port()
        if not self.port:
            raise OSError("未找到串口，请检查 Arduino 连接")
        self.baud = baud
        self.sim = False
        self._ser = None
        self._buf = ""

    @property
    def connected(self) -> bool:
        return self._ser is not None and self._ser.is_open

    def open(self) -> None:
        import serial

        self._ser = serial.Serial(self.port, self.baud, timeout=0.05)
        self._buf = ""
        # 打开串口会触发 DTR 复位，Nano 会重启；等固件启动并丢弃开机乱码/半行
        deadline = time.monotonic() + 2.5
        buf = ""
        while time.monotonic() < deadline:
            data = self._ser.read(4096)
            if data:
                buf += data.decode("ascii", errors="replace")
                if '"t":"status"' in buf or '"t":"hello"' in buf:
                    break
            time.sleep(0.02)
        self._buf = ""
        self._ser.reset_input_buffer()

    def flush(self) -> None:
        """丟弃接收缓冲里的积压旧事件（长时间计算没人读串口时会攒下），保证后续 done 不被淹没。"""
        if self._ser is not None:
            try:
                self._ser.reset_input_buffer()
            except Exception:
                pass
        self._buf = ""

    def close(self) -> None:
        if self._ser is not None:
            try:
                self._ser.close()
            except Exception:
                pass
            self._ser = None

    def send(self, line: str) -> None:
        if not self.connected:
            raise ConnectionError("串口未连接")
        self._ser.write((line.rstrip("\n") + "\n").encode("ascii"))
        self._ser.flush()

    def poll(self) -> list[str]:
        if not self.connected:
            return []
        events: list[str] = []
        try:
            data = self._ser.read(4096)
        except Exception:
            self.close()
            return events
        if data:
            self._buf += data.decode("ascii", errors="replace")
            while "\n" in self._buf:
                line, self._buf = self._buf.split("\n", 1)
                line = line.strip()
                if line.startswith("{"):
                    events.append(line)
        return events


class SimLink:
    """模拟链路：在 Python 里复刻固件行为（平滑运动、事件流），用于无硬件调试面板。"""

    name = "sim"

    def __init__(self, port: str = "SIM"):
        self.port = port
        self.baud = 115200
        self.sim = True
        self._open = False
        self._t0 = time.monotonic()
        self._q: deque[str] = deque()
        self._last = time.monotonic()
        self._last_status = 0.0
        self._axes = {
            s: {"att": 0, "pos": 135.0, "tgt": 135.0, "spd": protocol.DEFAULT_SPEED, "mov": 0}
            for s in protocol.SERVOS
        }

    @property
    def connected(self) -> bool:
        return self._open

    def open(self) -> None:
        self._open = True
        self._t0 = self._last = time.monotonic()
        self._q.append(json.dumps({"t": "hello", "fw": "0.1.0-sim"}))
        self._push_status()

    def close(self) -> None:
        self._open = False

    # ---- 内部 ----
    def _up_ms(self) -> int:
        return int((time.monotonic() - self._t0) * 1000)

    def _us(self, a: dict) -> int:
        return int(500 + a["pos"] * 2000 / 270 + 0.5)

    def _push_status(self) -> None:
        s = {}
        for k, a in self._axes.items():
            s[k] = {
                "att": a["att"], "pos": round(a["pos"], 1), "tgt": round(a["tgt"], 1),
                "spd": round(a["spd"]), "us": self._us(a), "mov": a["mov"],
            }
        self._q.append(json.dumps({
            "t": "status", "fw": "0.1.0-sim", "up": self._up_ms(), "hz": 480,
            "s": s,
        }))

    def _err(self, msg: str) -> None:
        self._q.append(json.dumps({"t": "err", "msg": msg}))

    def _tick(self) -> None:
        now = time.monotonic()
        dt = min(now - self._last, 0.1)
        self._last = now
        for k, a in self._axes.items():
            if not a["att"]:
                a["mov"] = 0
                continue
            diff = a["tgt"] - a["pos"]
            if abs(diff) < 0.05:
                if a["mov"]:
                    a["pos"] = a["tgt"]
                    a["mov"] = 0
                    self._q.append(json.dumps({"t": "done", "s": k, "pos": round(a["pos"], 1)}))
                continue
            step = a["spd"] * dt
            a["pos"] = a["tgt"] if abs(diff) <= step else a["pos"] + (step if diff > 0 else -step)
            a["mov"] = 1

    # ---- 对外 ----
    def send(self, line: str) -> None:
        if not self._open:
            raise ConnectionError("模拟链路未连接")
        self._tick()
        try:
            cmd = protocol.validate(line)
        except protocol.ProtocolError as e:
            self._err(str(e))
            return
        parts = cmd.split()
        verb = parts[0]
        if verb == "PING":
            self._q.append(json.dumps({"t": "pong", "id": 0, "fw": "0.1.0-sim", "up": self._up_ms()}))
        elif verb == "VER":
            self._q.append(json.dumps({"t": "ver", "fw": "0.1.0-sim"}))
        elif verb == "STATUS":
            self._push_status()
        elif verb == "MOV":
            a = self._axes[parts[1]]
            angle = float(parts[2])
            if len(parts) > 3:
                a["spd"] = float(parts[3])
            a["tgt"] = angle
            a["mov"] = 1 if a["att"] else 0
            if not a["att"]:
                self._err("MOV: servo detached, ignored")
        elif verb == "STOP":
            targets = protocol.SERVOS if len(parts) < 2 else (parts[1],)
            for k in targets:
                a = self._axes[k]
                a["tgt"] = a["pos"]
                a["mov"] = 0
            self._push_status()
        elif verb in ("ATTACH", "DETACH"):
            targets = protocol.SERVOS if parts[1] == "all" else (parts[1],)
            angles: dict[str, float | None] = {}
            if verb == "ATTACH" and len(parts) > 2:
                if parts[1] == "all":
                    angles = {"b": float(parts[2]), "t": float(parts[3]) if len(parts) > 3 else None}
                else:
                    angles = {parts[1]: float(parts[2])}
            for k in targets:
                a = self._axes[k]
                if verb == "ATTACH" and angles.get(k) is not None:
                    a["pos"] = a["tgt"] = angles[k]  # 使用上位机指定的上电角度
                a["att"] = 1 if verb == "ATTACH" else 0
                if verb == "DETACH":
                    a["mov"] = 0
            self._push_status()

    def flush(self) -> None:
        self._q.clear()

    def poll(self) -> list[str]:
        if not self._open:
            return []
        self._tick()
        now = time.monotonic()
        if now - self._last_status >= 0.1:
            self._last_status = now
            self._push_status()
        events = list(self._q)
        self._q.clear()
        return events
