from unittest.mock import Mock

import numpy as np
import pytest
from ruamel.yaml import YAML

import set_robot_id
from camera_calibrate import roi_yaml
from src import calib, session
from src.errors import RobotError
from src.servo import LinkServo
from src.vision_io import sample_boxes


def test_calibration_boxes_follow_confirmed_points():
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    points = [[x, y] for y in (100, 300, 500) for x in (100, 300, 500)]
    assert list(sample_boxes(frame, [], [100, 100])) == [(40, 40, 160, 160)]
    assert list(sample_boxes(frame, points[:1], [10, 10])) == [
        (40, 40, 160, 160), (0, 0, 70, 70),
    ]
    # 鼠标靠近中心点时，已选的框不应缩小。
    boxes = list(sample_boxes(frame, points[:5], [301, 301]))
    assert boxes[4] == (220, 220, 380, 380)
    assert list(sample_boxes(frame, points))[4] == boxes[4]


def test_config_selection(tmp_path, monkeypatch):
    monkeypatch.setattr(calib, "CONFIGS", tmp_path)
    default = calib.config_path(0)
    assert default == tmp_path / "config.yaml"
    assert not calib.Calib.load(default).confirmed
    default.write_text("existing")
    assert calib.config_path(0).read_text() == "existing"
    with pytest.raises(FileNotFoundError, match="001.yaml"):
        calib.config_path(1)
    numbered = tmp_path / "001.yaml"
    numbered.touch()
    assert calib.config_path(1) == numbered


def test_roi_pastes_under_camera():
    points = [[i, i + 1] for i in range(9)]
    text = "camera:\n  name: SHUNCCM\n" + roi_yaml(points)
    assert YAML().load(text)["camera"]["roi"] == points


def test_legacy_board_and_invalid_id():
    link = Mock()
    servo = LinkServo(link)
    link.poll.return_value = ['{"t":"pong","fw":"0.1.0"}']
    assert servo.ping() == ("0.1.0", 0)
    for event in ['{"t":"pong","fw":"0.2.0"}', '{"t":"pong","fw":"0.2.0","id":255}']:
        link.poll.return_value = [event]
        with pytest.raises(RobotError):
            servo.ping()


def test_write_and_verify_id(monkeypatch):
    link = Mock()
    monkeypatch.setattr(set_robot_id, "SerialLink", lambda port: link)
    before = ['{"t":"pong","fw":"0.2.0","id":0}']
    after = ['{"t":"pong","fw":"0.2.0","id":2}']
    link.poll.side_effect = [before, after]
    set_robot_id.main(["2"])
    assert [c.args[0] for c in link.send.call_args_list] == ["PING", "SETID 2", "PING"]
    link.poll.side_effect = [before, before]
    with pytest.raises(SystemExit):
        set_robot_id.main(["2"])


def test_missing_robot_config_stops_before_camera_and_motion(tmp_path, monkeypatch):
    link = Mock()
    link.poll.return_value = ['{"t":"pong","fw":"0.2.0","id":3}']
    monkeypatch.setattr(session, "SerialLink", lambda port: link)
    monkeypatch.setattr(calib, "CONFIGS", tmp_path)
    camera = Mock()
    monkeypatch.setattr(session, "open_camera", camera)
    with pytest.raises(FileNotFoundError, match="003.yaml"):
        session._run_robot(Mock(), Mock(), port="COM5")
    camera.assert_not_called()
    link.send.assert_called_once_with("PING")
    link.close.assert_called_once()
