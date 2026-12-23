from types import SimpleNamespace

import pytest

from src import vision_io
from src.errors import RobotError


def test_camera_index_follows_name(monkeypatch):
    devices = [SimpleNamespace(name="Integrated Camera", index=0)]
    monkeypatch.setattr(vision_io, "enumerate_cameras", lambda backend: devices)
    with pytest.raises(RobotError, match="找不到"):
        vision_io.camera_index("SHUNCCM")

    devices.append(SimpleNamespace(name="SHUNCCM", index=1))
    assert vision_io.camera_index("SHUNCCM") == 1

    devices.append(SimpleNamespace(name="SHUNCCM", index=2))
    with pytest.raises(RobotError, match="多个"):
        vision_io.camera_index("SHUNCCM")
