"""串口协议：命令构造、合法性校验、状态解析。

协议为文本行命令 + JSON 行应答，与 firmware/mini_cube_solver_nano/mini_cube_solver_nano.ino 一一对应。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

SERVOS = ("b", "t")  # b=底部舵机(托盘)  t=顶部舵机(翻转盖)
SERVO_NAMES = {"b": "底部舵机（托盘）", "t": "顶部舵机（翻转盖）"}
ANGLE_MIN, ANGLE_MAX = 0.0, 270.0
SPEED_MIN, SPEED_MAX = 1.0, 720.0
DEFAULT_SPEED = 120.0

# 允许下发的命令白名单（面板与测试共用）
CMD_RE = re.compile(
    r"^(?:PING|VER|STATUS"
    r"|STREAM [01]"
    r"|MOV [bt] \d{1,3}(?:\.\d{1,2})?(?: \d{1,3}(?:\.\d{1,2})?)?"
    r"|STOP(?: [bt])?"
    r"|(?:ATTACH|DETACH) (?:[bt]|all)(?: \d{1,3}(?:\.\d{1,2})?(?: \d{1,3}(?:\.\d{1,2})?)?)?"
    r")$"
)


class ProtocolError(ValueError):
    """非法命令。"""


def validate(cmd: str) -> str:
    """校验并规范化命令；非法抛 ProtocolError。"""
    cmd = " ".join(cmd.split())
    if not CMD_RE.match(cmd):
        raise ProtocolError(f"非法命令: {cmd!r}")
    parts = cmd.split()
    if parts[0] == "MOV":
        angle = float(parts[2])
        if not ANGLE_MIN <= angle <= ANGLE_MAX:
            raise ProtocolError(f"角度超出 {ANGLE_MIN:.0f}~{ANGLE_MAX:.0f}: {angle}")
        if len(parts) > 3:
            speed = float(parts[3])
            if not SPEED_MIN <= speed <= SPEED_MAX:
                raise ProtocolError(f"速度超出 {SPEED_MIN:.0f}~{SPEED_MAX:.0f}: {speed}")
    elif parts[0] == "ATTACH":
        for tok in parts[2:]:
            angle = float(tok)
            if not ANGLE_MIN <= angle <= ANGLE_MAX:
                raise ProtocolError(f"角度超出 {ANGLE_MIN:.0f}~{ANGLE_MAX:.0f}: {angle}")
    return cmd


def cmd_move(servo: str, angle: float, speed: float | None = None) -> str:
    assert servo in SERVOS
    cmd = f"MOV {servo} {angle:.1f}"
    if speed is not None:
        cmd += f" {speed:.0f}"
    return validate(cmd)


def cmd_stop(servo: str | None = None) -> str:
    return validate(f"STOP {servo}" if servo else "STOP")


def cmd_attach(
    servo: str | None = None,
    attach: bool = True,
    bottom_deg: float | None = None,
    top_deg: float | None = None,
) -> str:
    """ATTACH 可指定上电角度（b、t 顺序）。"""
    verb = "ATTACH" if attach else "DETACH"
    cmd = f"{verb} {servo or 'all'}"
    if attach:
        if servo == "b":
            if bottom_deg is not None:
                cmd += f" {bottom_deg:.1f}"
        elif servo == "t":
            if top_deg is not None:
                cmd += f" {top_deg:.1f}"
        else:
            if bottom_deg is not None and top_deg is not None:
                cmd += f" {bottom_deg:.1f} {top_deg:.1f}"
    return validate(cmd)


# ---------- 状态解析 ----------

@dataclass
class ServoState:
    attached: bool = False
    pos: float = 0.0     # 当前角度
    tgt: float = 0.0     # 目标角度
    speed: float = DEFAULT_SPEED
    us: int = 0          # 当前脉宽
    moving: bool = False

    @classmethod
    def from_json(cls, d: dict) -> "ServoState":
        return cls(
            attached=bool(d.get("att")),
            pos=float(d.get("pos", 0.0)),
            tgt=float(d.get("tgt", 0.0)),
            speed=float(d.get("spd", DEFAULT_SPEED)),
            us=int(d.get("us", 0)),
            moving=bool(d.get("mov")),
        )


@dataclass
class Status:
    """一条 status 事件的解析结果；raw 保留原始 dict 供面板直接转发。"""
    fw: str = ""
    uptime_ms: int = 0
    loop_hz: int = 0
    servos: dict[str, ServoState] = field(default_factory=dict)
    raw: dict = field(default_factory=dict)

    @classmethod
    def from_json(cls, d: dict) -> "Status":
        return cls(
            fw=str(d.get("fw", "")),
            uptime_ms=int(d.get("up", 0)),
            loop_hz=int(d.get("hz", 0)),
            servos={k: ServoState.from_json(v) for k, v in d.get("s", {}).items()},
            raw=d,
        )


def parse_event(line: str) -> tuple[str, dict] | None:
    """解析一行 JSON 事件，返回 (类型, 原始 dict)；不是合法 JSON 返回 None。"""
    line = line.strip()
    if not line.startswith("{"):
        return None
    try:
        d = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(d, dict):
        return None
    return str(d.get("t", "?")), d
