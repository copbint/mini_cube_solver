"""演示状态机：模拟还原并停在结果画面，以及没确认标定就不能上电。"""

from src.cube_status_manager import Pose, SOLVED, is_solved
from src.dashboard import Dashboard
from src.servo import LinkServo, MemoryServo
from src.calib import Calib
from src.link import SimLink
from src.action_executor import ActionExecutor
from src.session import Session
from src.sim_camera import SimCamera
from src.watch import cube_present


def _session(camera, *, virtual=True, confirmed=True) -> Session:
    calib = Calib.load()
    calib.wait_after_move_seconds = dict.fromkeys(calib.wait_after_move_seconds, 0.0)
    calib.confirmed = confirmed
    ui = Dashboard()
    servo = MemoryServo()
    return Session(servo, camera, ui, calib, virtual=virtual, seed=1)


def test_empty_tray_is_absent_and_cube_is_present():
    cam = SimCamera()
    assert not cube_present(cam.read(), cam.roi)
    cam.pose = Pose.identity()
    assert cube_present(cam.read(), cam.roi)


def test_colored_background_above_empty_tray():
    camera = SimCamera()
    frame = camera.read()
    frame[:360] = (150, 120, 0)
    assert not cube_present(frame, camera.roi)


def test_bright_background_and_one_way_stripes_are_absent():
    camera = SimCamera()
    frame = camera.read()
    frame[:] = (80, 150, 90)
    assert not cube_present(frame, camera.roi)
    frame[:, 568:576] = frame[:, 704:712] = 0
    assert not cube_present(frame, camera.roi)


def test_grid_with_textured_centers_is_absent():
    camera = SimCamera()
    camera.pose = Pose.identity()
    frame = camera.read()
    for x, y in camera.roi:
        frame[y-25:y+25:2, x-25:x+25] = 0
    assert not cube_present(frame, camera.roi)


def test_standby_waits_three_seconds_after_detecting_cube(monkeypatch):
    camera = SimCamera()
    session = _session(camera)
    session.servo.attach()
    empty = camera.read()
    camera.pose = Pose.identity()
    present = camera.read()
    frames = iter((empty, empty, present, present))
    seen = []

    def read():
        seen.append(next(frames))
        return seen[-1]

    monkeypatch.setattr(camera, "read", read)
    waits = []
    monkeypatch.setattr(session, "pause", lambda seconds: waits.append((len(seen), seconds)))
    monkeypatch.setattr("src.session.time.monotonic", lambda: 0.0)
    session.wait_cube_present()

    assert len(seen) == 4
    assert waits == [(4, 1)] * 3
    assert session.servo.position("t") == session.calib.top["read"]
    assert session.servo.position("b") == session.calib.bottom["home"]


def test_next_round_requires_stable_empty_tray_then_replacement(monkeypatch):
    camera = SimCamera()
    session = _session(camera, virtual=False)
    session.roi = camera.roi
    session.servo.attach()
    empty = camera.read()
    camera.pose = Pose.identity()
    cube = camera.read()
    # 短暂漏检后魔方还在，直到最后连续四帧空托盘才算取走。
    frames = iter([cube, empty, empty, cube, cube, empty, empty, empty, empty])
    monkeypatch.setattr(session, "_fresh_frame", lambda: cube)
    now = 0.0

    def read():
        nonlocal now
        now += 0.25
        return next(frames)

    monkeypatch.setattr(camera, "read", read)
    monkeypatch.setattr("src.watch.time.monotonic", lambda: now)
    session.finish("solve", 10)
    assert session.exec.cover == "read"
    assert next(frames, None) is None

    frames = iter([empty, empty, cube, cube])
    waits = []
    monkeypatch.setattr(session, "pause", waits.append)
    session.wait_cube_present()
    assert next(frames, None) is None
    assert waits == [1] * 3


def test_sim_stays_on_result_after_one_round(monkeypatch):
    session = _session(SimCamera())
    initial_states = []
    views = []
    session.dashboard.publish = views.append
    scan = session.scan

    def record_scan(log):
        state = scan(log)
        initial_states.append(state)
        return state

    monkeypatch.setattr(session, "scan", record_scan)
    assert session.camera.pose is None

    session.run()

    assert len(initial_states) == 1
    assert not is_solved(initial_states[0])
    assert session.dashboard.title == "还原成功"
    assert is_solved(session.pose.state)

    first_scan = next(view for view in views if view.fsr_steps and not view.moves)
    assert first_scan.progress == 0 and all(color is None for color in first_scan.facelet_bgr)
    assert len(first_scan.fsr_steps) == 6
    assert any(view.moves and view.action_offset is not None for view in views)
    animated = [view for view in views if view.motion]
    assert {view.motion[0] for view in animated} == {"T", "S", "W"}
    assert all(view.frame is None and not view.roi for view in animated)
    assert views[-1].motion is None
    assert (views[-1].orientation == session.pose.m).all()
    assert views[-1].progress == 1 and views[-1].action_offset is None
    assert views[-1].t_end is not None


def test_hardware_stays_on_error_when_calibration_is_unconfirmed():
    session = _session(SimCamera(), virtual=False, confirmed=False)

    session.run()

    assert "重启程序" in session.dashboard.subtitle
    assert session.servo.log == []


def test_layer_turn_overshoots_then_waits():
    servo = MemoryServo()
    calib = Calib.load()
    servo.attach(calib.bottom["home"], calib.top["open"])
    exe = ActionExecutor(servo, calib, pause=lambda _s: None)
    exe.run("W1")
    # 从托盘正位拧到 +90°，先过冲，再回到目标角度。
    target = calib.bottom_deg(90)
    direction = 1 if target > calib.bottom_deg(0) else -1
    extra = min(270.0, max(0.0, target + direction * calib.bottom["overshoot"]))
    assert servo.log == [
        ("t", calib.top["close"]), ("b", extra), ("b", target), ("t", calib.top["open"]),
    ]
    assert exe.bottom_logical_angle == 90


def test_link_servo_reaches_target_on_sim_firmware():
    link = SimLink()
    link.open()
    servo = LinkServo(link)
    servo.attach()
    servo.move("t", 100, 720)
    assert abs(servo.position("t") - 100) < 1.5
    link.close()


def test_dashboard_renders_partial_net():
    ui = Dashboard()
    ui.heading = "src"
    ui.facelet_bgr = [None] * 54
    ui.facelet_bgr[0] = (40, 40, 220)
    ui.state = SOLVED
    img = ui.render()
    assert img.size == (1600, 900)
    assert img.mode == "RGB"
