"""演示大屏：摄像头画面、展开图、解法进度和计时。"""
from __future__ import annotations

import time
from copy import deepcopy
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .cube_status_manager import FACES
from .vision_io import sample_boxes

W, H = 1600, 900
BG = (24, 20, 18)
ACCENT = (255, 190, 60)
# 标准配色（BGR）：U 白 R 红 F 绿 D 黄 L 橙 B 蓝
DEFAULT_COLORS = {
    "U": (240, 240, 240),
    "R": (40, 40, 220),
    "F": (60, 180, 40),
    "D": (40, 220, 240),
    "L": (20, 130, 255),
    "B": (200, 90, 20),
}


@lru_cache(maxsize=None)
def _font(size: int):
    for name in ("msyh.ttc", "simhei.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


FONTS = {s: _font(s) for s in (20, 26, 34, 64)}


class Dashboard:
    def __init__(self, publish=None):
        self.publish = publish
        self._next_preview = 0.0
        self.colors = dict(DEFAULT_COLORS)
        self.frame: np.ndarray | None = None
        self.roi: list[list[int]] = []
        self.heading = "src"
        self._reset_round()
        self.title = "准备就绪"
        self.subtitle = ""

    def _reset_round(self) -> None:
        self.state: str | None = None
        self.moves: list[str] = []
        self.fsr_steps: list[tuple[str, str]] = []
        self.move_idx = -1
        self.action_offset: int | None = None
        self.progress = 0.0
        self.t_start: float | None = None
        self.t_end: float | None = None
        self.stats = ""
        self.facelet_bgr: list | None = [None] * 54

    def status(self, title: str, subtitle: str = "") -> None:
        self.title, self.subtitle = title, subtitle
        self.refresh()

    def waiting_for_cube(self) -> None:
        self._reset_round()
        self.status("请放入魔方", "放稳后会自己开始")

    def cube_detected(self) -> None:
        self.status("请放入魔方", "检测到魔方")

    def scan_started(self, sequences: tuple[str, ...], roi: list[list[int]]) -> None:
        self.t_start = time.time()
        self.roi = roi
        self.fsr_steps = [
            (f"第 {n} 面", seq) for n, seq in enumerate(sequences, start=1)
        ]
        self.status("扫描魔方")

    def face_captured(
        self, n: int, total: int, step: int, frame: np.ndarray,
        samples: list[tuple[int, int, int] | None],
    ) -> None:
        self.move_idx = step
        self.frame = frame
        self.facelet_bgr = samples
        self.progress = n / total
        self.status("扫描魔方", f"已拍摄 {n}/{total} 面")

    def cube_recognized(self, state: str, colors: dict[str, tuple[int, int, int]]) -> None:
        self.state = state
        self.colors.update(colors)
        self.facelet_bgr = None

    def plan_started(self, mode: str, moves: list[str], steps: list[tuple[str, str]]) -> None:
        self.moves = moves
        self.fsr_steps = steps
        self.move_idx = -1
        self.progress = 0.0
        title = "还原中" if mode == "solve" else "魔方已经还原，打乱魔方中"
        self.status(title)

    def action_started(self, step: int, offset: int) -> None:
        self.move_idx = step
        self.action_offset = offset
        self.refresh()

    def cube_moved(self, state: str) -> None:
        if self.state is not None:
            self.state = state

    def sequence_finished(self) -> None:
        self.action_offset = None

    def move_completed(self, completed: int) -> None:
        self.progress = completed / len(self.moves)

    def round_finished(self, mode: str, elapsed: float, *, take_cube: bool) -> None:
        self.t_end = time.time()
        self.progress = 1
        if mode == "solve":
            self.stats = f"解法 {len(self.moves)} 步"
            subtitle = f"用时 {elapsed:.0f} 秒"
            if take_cube:
                subtitle += "。请取走魔方"
            self.status("还原成功", subtitle)
        else:
            self.stats = f"打乱 {len(self.moves)} 步"
            self.status("打乱完成", "拿起再放回去，看我还原它")

    def show_error(self, title: str, hint: str) -> None:
        self.t_end = time.time()
        self.sequence_finished()
        self.status(title, f"{hint}。处理后重启程序")

    # ---- 绘制 ----
    def _visible(self) -> bool:
        return self.state is not None or self.facelet_bgr is not None

    def _bgr(self, idx: int):
        if self.facelet_bgr is not None and self.facelet_bgr[idx] is not None:
            return self.facelet_bgr[idx]
        if self.state and self.state[idx] in self.colors:
            return self.colors[self.state[idx]]
        return (55, 52, 48)

    def _draw_net(self, draw, x0, y0, s):
        if not self._visible():
            return
        layout = {"U": (1, 0), "L": (0, 1), "F": (1, 1), "R": (2, 1), "B": (3, 1), "D": (1, 2)}
        for f, (fx, fy) in layout.items():
            base = FACES.index(f) * 9
            for k in range(9):
                x = x0 + (fx * 3 + k % 3) * s
                y = y0 + (fy * 3 + k // 3) * s
                draw.rectangle((x + 1, y + 1, x + s - 2, y + s - 2), fill=self._bgr(base + k)[::-1])

    def render(self) -> Image.Image:
        img = Image.new("RGB", (W, H), BG[::-1])
        d = ImageDraw.Draw(img)
        cam_box = (30, 90, 790, 517)
        if self.frame is not None:
            fh, fw = self.frame.shape[:2]
            scale = min((cam_box[2] - cam_box[0]) / fw, (cam_box[3] - cam_box[1]) / fh)
            view = Image.fromarray(self.frame[:, :, ::-1]).resize(
                (int(fw * scale), int(fh * scale)), Image.Resampling.BILINEAR
            )
            img.paste(view, cam_box[:2])
            sx, sy = view.width / fw, view.height / fh
            ox, oy = cam_box[:2]
            for left, top, right, bottom in sample_boxes(self.frame, self.roi):
                box = (ox + int(left * sx), oy + int(top * sy),
                       ox + int(right * sx), oy + int(bottom * sy))
                d.rectangle(box, outline=ACCENT[::-1], width=2)
        else:
            d.rectangle(cam_box, outline=(50, 55, 60), width=2)

        net_left, net_top = cam_box[2] + 20, 95
        cell = min((W - 30 - net_left) // 12, (690 - net_top) // 9)
        self._draw_net(d, net_left, net_top, cell)
        d.text((30, 25), self.heading, font=FONTS[34], fill=(255, 255, 255))
        d.text((30, 560), self.title, font=FONTS[64], fill=(60, 190, 255))
        d.text((30, 650), self.subtitle, font=FONTS[26], fill=(200, 200, 200))
        pct_text = ""
        if self.moves:
            pct = int(round(min(1.0, max(0.0, self.progress)) * 100))
            pct_text = f"还原进度 {pct}%"
        if self.stats and pct_text:
            d.text((30, 865), self.stats + "  ", font=FONTS[20], fill=(160, 160, 160))
            off = d.textlength(self.stats + "  ", font=FONTS[20])
            d.text((30 + off, 865), pct_text, font=FONTS[20], fill=(60, 190, 255))
        elif pct_text:
            d.text((30, 865), pct_text, font=FONTS[20], fill=(60, 190, 255))
        else:
            d.text((30, 865), self.stats, font=FONTS[20], fill=(160, 160, 160))
        self._draw_steps(d)
        return img

    def _draw_steps(self, draw: ImageDraw.ImageDraw) -> None:
        left, right = 30, W - 30
        steps = self.fsr_steps or [(move, "") for move in self.moves]
        if steps:
            # 两行共享列宽，按实际字宽缩小字体以保持单行。
            for size in range(20, 0, -1):
                move_font, seq_font = _font(size + 8), _font(size)
                widths = [
                    max(draw.textlength(move or "归位", font=move_font),
                        draw.textlength(seq, font=seq_font)) + size // 2
                    for move, seq in steps
                ]
                if sum(widths) <= right - left:
                    break

            x = left
            for i, ((move, seq), width) in enumerate(zip(steps, widths)):
                color = (230, 230, 230)
                if i == self.move_idx:
                    color = (60, 190, 255)
                elif i < self.move_idx:
                    color = (110, 110, 110)
                draw.text((x, 700), move or "归位", font=move_font, fill=color)
                offset = self.action_offset if i == self.move_idx else None
                self._draw_sequence(draw, x, seq, seq_font, offset, i < self.move_idx)
                x += width
            right = min(right, int(x))

        draw.rectangle((left, 785, right, 815), fill=(50, 55, 60))
        fill_x = left + int((right - left) * min(1.0, max(0.0, self.progress)))
        if fill_x > left:
            draw.rectangle((left, 785, fill_x, 815), fill=(60, 190, 255))

    @staticmethod
    def _draw_sequence(draw, x, seq, font, offset, completed=False):
        pending, done, active = (230, 230, 230), (110, 110, 110), (60, 190, 255)
        if offset is None:
            draw.text((x, 745), seq, font=font, fill=done if completed else pending)
            return
        prefix, token, suffix = seq[:offset], seq[offset:offset + 2], seq[offset + 2:]
        for part, color in ((prefix, done), (token, active), (suffix, pending)):
            draw.text((x, 745), part, font=font, fill=color)
            x += draw.textlength(part, font=font)

    def refresh(self) -> None:
        if self.publish is None:
            return
        # 复用只读摄像头帧，发布回调函数不需要copy
        snapshot = deepcopy(self, {id(self.frame): self.frame, id(self.publish): None})
        self.publish(snapshot)

    def preview(self, frame: np.ndarray) -> None:
        self.frame = frame
        now = time.monotonic()
        if now >= self._next_preview:
            self._next_preview = now + 0.1
            self.refresh()
