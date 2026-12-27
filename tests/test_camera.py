from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src import vision_io
from src.errors import RobotError


@pytest.mark.parametrize("exposure, expected", [(None, -6), (-9, -9)])
def test_fixed_exposure(monkeypatch, exposure, expected):
    cap = Mock()
    monkeypatch.setattr(vision_io, "camera_index", lambda name: 0)
    monkeypatch.setattr(vision_io.cv2, "VideoCapture", lambda index, backend: cap)
    vision_io.open_camera("SHUNCCM", exposure)
    cap.set.assert_any_call(vision_io.cv2.CAP_PROP_AUTO_EXPOSURE, 0)
    cap.set.assert_any_call(vision_io.cv2.CAP_PROP_EXPOSURE, expected)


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
