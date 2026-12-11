"""从 YAML 读取舵机和摄像头标定参数。"""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from pathlib import Path
from shutil import copyfile

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedSeq

PATH = Path(__file__).resolve().parent.parent / "config.yaml"


@dataclass
class CameraCalib:
    index: int
    roi: list[list[int]]  # 拍照位 9 个色块中心，顺序见 cube_status_manager.up_face_indexes


@dataclass
class Calib:
    confirmed: bool
    bottom: dict
    top: dict
    speed: dict
    wait_after_move_seconds: dict
    scramble_moves: int
    camera: CameraCalib

    def bottom_deg(self, bottom_logical_angle: int) -> float:
        return float({-90: self.bottom["neg90"], 0: self.bottom["home"], 90: self.bottom["pos90"]}[bottom_logical_angle])

    def save(self, path: Path = PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        yaml = YAML()
        yaml.indent(mapping=2, sequence=4, offset=2)
        raw = (yaml.load(path.read_text(encoding="utf-8")) or {}) if path.exists() else {}
        for key, value in asdict(self).items():
            if isinstance(value, dict) and isinstance(raw.get(key), dict):
                raw[key].update({k: v for k, v in value.items() if k not in raw[key] or raw[key][k] != v})
            elif key not in raw or raw[key] != value:
                raw[key] = value
        points = raw["camera"]["roi"]
        for i, point in enumerate(points):
            if not isinstance(point, CommentedSeq):
                points[i] = CommentedSeq(point)
            points[i].fa.set_flow_style()  # 每个采样点单独一行：[x, y]
        with path.open("w", encoding="utf-8", newline="\n") as stream:
            yaml.dump(raw, stream)

    @classmethod
    def load(cls, path: Path = PATH) -> "Calib":
        def required(mapping, keys, prefix=""):
            if not isinstance(mapping, dict):
                raise ValueError(f"{path}: {prefix.rstrip('.') or '配置'}必须是映射")
            for key in keys:
                if key not in mapping or mapping[key] is None:
                    raise ValueError(f"{path}: 缺少配置值 {prefix}{key}")
            return {key: mapping[key] for key in keys}

        if path == PATH and not path.exists():
            copyfile(PATH.with_name("config.example.yaml"), path)
        raw = YAML().load(path)
        config = required(raw, [item.name for item in fields(cls)])
        for name, keys in (
            ("bottom", ("neg90", "home", "pos90", "overshoot")),
            ("top", ("open", "read", "close", "tip")),
            ("speed", ("tip", "spin", "twist", "cover")),
            ("wait_after_move_seconds", ("tip", "spin", "twist", "cover")),
        ):
            required(config[name], keys, f"{name}.")
        camera = required(
            config["camera"], [item.name for item in fields(CameraCalib)], "camera.",
        )
        config["camera"] = CameraCalib(**camera)
        return cls(**config)
