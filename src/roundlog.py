"""每一轮的扫描照片、识别结果和解法。写到 logs/日期时间/。"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import cv2

from .planner import join_plan


class RoundLog:
    def __init__(self, root: Path | None = None):
        root = root or Path(__file__).resolve().parent.parent / "logs"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        self.dir = root / stamp
        self.dir.mkdir(parents=True, exist_ok=True)
        self._record = {
            "result": "error",
            "mode": "",
            "state": "",
            "solution": [],
            "robot": "",
            "seconds": 0,
            "error": "",
        }

    def save_face(self, index: int, frame) -> None:
        cv2.imwrite(str(self.dir / f"face{index}.png"), frame)

    def recognized(self, state: str) -> None:
        self._record["state"] = state

    def actions_completed(self, mode: str, moves: list[str], steps: list[tuple[str, str]]) -> None:
        self._record.update(mode=mode, solution=moves, robot=join_plan(steps))

    def succeeded(self) -> None:
        self._record["result"] = "ok"

    def failed(self, title: str) -> None:
        self._record["error"] = title

    def finish(self, elapsed: float) -> None:
        self._record["seconds"] = round(elapsed, 2)
        (self.dir / "result.json").write_text(
            json.dumps(self._record, ensure_ascii=False, indent=2), encoding="utf-8"
        )
