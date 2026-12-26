"""从 YAML 读取舵机和摄像头标定参数。"""
from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path
from shutil import copyfile

from ruamel.yaml import YAML

CONFIGS = Path(__file__).resolve().parent.parent / "configs"
TEMPLATE = CONFIGS / "config.example.yaml"


def config_path(robot_id: int) -> Path:
    if robot_id:
        path = CONFIGS / f"{robot_id:03d}.yaml"
        if not path.exists():
            raise FileNotFoundError(f"缺少 configs/{path.name}，请复制配置模板并完成标定")
        return path

    path = CONFIGS / "config.yaml"
    if not path.exists():
        copyfile(TEMPLATE, path)
    return path


@dataclass
class CameraCalib:
    name: str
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

    @classmethod
    def load(cls, path: Path = TEMPLATE) -> "Calib":
        def required(mapping, keys, prefix=""):
            if not isinstance(mapping, dict):
                raise ValueError(f"{path}: {prefix.rstrip('.') or '配置'}必须是映射")
            for key in keys:
                if key not in mapping or mapping[key] is None:
                    raise ValueError(f"{path}: 缺少配置值 {prefix}{key}")
            return {key: mapping[key] for key in keys}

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
