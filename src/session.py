"""演示状态机：自检、等待放入、扫描、还原或打乱、等待取走。"""
from __future__ import annotations

import random
import time
from threading import Event

import numpy as np

from src import solver
from src.cube_status_manager import (
    Pose,
    SCAN_BEFORE,
    SOLVED,
    apply_moves,
    is_solved,
    random_scramble,
    up_face_indexes,
)
from src.servo import LinkServo
from src.dashboard import Dashboard
from src.vision import classify
from src.calib import Calib, config_path
from src.errors import OperatorStop, RobotError
from src.link import SerialLink, SimLink
from src.action_executor import ActionExecutor
from src.planner import plan
from src.roundlog import RoundLog
from src.sim_camera import SimCamera
from src.vision_io import open_camera, read_frame, sample_bgr
from src.watch import Stillness, cube_present



class Session:
    def __init__(
        self, servo, camera, ui: Dashboard, calib: Calib, *,
        virtual: bool, seed: int | None = None, isClosedEvent: Event | None = None,
    ):
        self.servo = servo
        self.camera = camera
        self.dashboard = ui
        self.calib = calib
        self.virtual = virtual
        self.roi = camera.roi if virtual else calib.camera.roi
        self.exec = ActionExecutor(servo, calib, self.pause)
        self.pose = Pose.identity()
        self.isClosedEvent = isClosedEvent if isClosedEvent is not None else Event()
        self.rng = random.Random(seed)

    def pause(self, seconds: float) -> None:
        if self.isClosedEvent.wait(seconds):
            raise OperatorStop()

    def _check_open(self) -> None:
        if self.isClosedEvent.is_set():
            raise OperatorStop()

    def _fresh_frame(self, drain: float = 0.35) -> np.ndarray:
        """DirectShow 摄像头在不读帧期间会留存一帧旧画面（CAP_PROP_BUFFERSIZE 对它无效）。

        舵机运动期间没人读帧，read() 会先弹出空闲期开头那帧旧的。
        这里先排空缓存，再取排空窗口末尾的新鲜帧。
        """
        frame = self.camera.read()
        end = time.monotonic() + drain
        while time.monotonic() < end:
            self._check_open()
            frame = self.camera.read()
        return frame

    def place_scrambled_cube(self) -> None:
        moves = random_scramble(self.calib.scramble_moves, self.rng)
        self.pose = Pose.identity(apply_moves(SOLVED, moves))
        self.camera.pose = self.pose

    def run(self) -> None:
        try:
            self.boot()
            while True:
                self.one_round()
                if self.virtual:
                    break
        except OperatorStop:
            pass
        except RobotError as err:
            self.show_error(err)
        finally:
            self.shutdown()

    def boot(self) -> None:
        if not self.virtual and not self.calib.confirmed:
            raise RobotError(
                "标定未完成",
                "请参照标定流程进行标定，标定完成后把 confirmed 改成 true",
            )

        self.dashboard.status("开机自检", "正在打开摄像头")
        self.dashboard.preview(self.camera.read())

        self.dashboard.status("开机自检", "舵机上电夹紧")
        self.servo.attach(self.calib.bottom["home"], self.calib.top["open"])

    def one_round(self) -> None:
        if self.virtual:
            self.place_scrambled_cube()
        else:
            self.pose = Pose.identity()
        log = RoundLog()
        t0 = time.monotonic()
        try:
            self.wait_cube_present()
            t0 = time.monotonic()
            state = self.scan(log)
            log.recognized(state)
            mode, moves, steps = self.act(state)
            log.actions_completed(mode, moves, steps)
            self.finish(mode, time.monotonic() - t0)
        except RobotError as err:
            log.failed(err.title)
            raise
        else:
            log.succeeded()
        finally:
            elapsed = time.monotonic() - t0
            log.finish(elapsed)
        print(f"{mode}: {' '.join(moves)}")
        print(f"结果 {self.dashboard.title}  {round(elapsed, 2)}s  日志 {log.dir}")

    def wait_cube_present(self) -> None:
        self.exec.bottom_to(0, overshoot=False)
        self.exec.goto_cover("read")
        self.dashboard.waiting_for_cube()
        still = Stillness()
        while True:
            self._check_open()
            frame = self.camera.read()
            self.dashboard.preview(frame)
            quiet, _ = still.update(frame, 8.0)
            if quiet and cube_present(frame, self.roi):
                for seconds in range(3, 0, -1):
                    self.dashboard.cube_detected(seconds)
                    self.pause(1)
                return

    def scan(self, log: RoundLog) -> str:
        self.dashboard.scan_started(SCAN_BEFORE, self.roi)
        samples = [None] * 54
        for step, seq in enumerate(SCAN_BEFORE):
            n = step + 1
            self.play(seq, step)
            self.exec.goto_cover("read")
            self.pause(self.calib.wait_after_move_seconds["cover"])
            frame = self._fresh_frame()
            log.save_face(n, frame)
            idxs = up_face_indexes(self.pose.m)
            bgrs = sample_bgr(frame, self.roi)
            for idx, bgr in zip(idxs, bgrs):
                samples[idx] = tuple(int(v) for v in bgr)
            self.dashboard.face_captured(n, len(SCAN_BEFORE), step, frame, samples)
        result = classify(samples) if all(sample is not None for sample in samples) else None
        if result is None or result.error:
            raise RobotError("识别失败", "检查光照，或重新标定 9 个色块的位置后再放一次")
        state = result.state
        if self.virtual and state != self.pose.state:
            raise RobotError("模拟识别和模型不一致", "内部错误")
        self.pose.state = state
        self.dashboard.cube_recognized(self.pose, dict(zip("URFDLB", result.display_bgr())))
        return state

    def act(self, state: str) -> tuple[str, list[str], list[tuple[str, str]]]:
        if not self.virtual and is_solved(state):
            mode = "scramble"
            moves = random_scramble(self.calib.scramble_moves)
        else:
            mode = "solve"
            self.dashboard.status("计算解法")
            try:
                moves = solver.solve(state)
            except ValueError as err:
                raise RobotError("求解失败", str(err)) from err
        steps = plan(moves, self.pose, require_solved=(mode == "solve"))
        self.dashboard.plan_started(mode, moves, steps)
        for i, (label, seq) in enumerate(steps):
            self.play(seq, i)
            if label:
                self.dashboard.move_completed(i + 1)
        return mode, moves, steps

    def finish(self, mode: str, elapsed: float) -> None:
        # 取走和放入都要在采样点标定时的拍照位判断。
        self.exec.goto_cover("open" if self.virtual else "read")
        self.dashboard.round_finished(mode, elapsed, take_cube=not self.virtual)
        if not self.virtual:
            self._wait_until_taken()

    def _wait_until_taken(self) -> None:
        self._fresh_frame()
        still = Stillness()
        while True:
            self._check_open()
            frame = self.camera.read()
            self.dashboard.preview(frame)
            if cube_present(frame, self.roi):
                still = Stillness()
                continue
            quiet, dur = still.update(frame, 8.0)
            if quiet and dur >= 0.5:
                return

    def play(self, seq: str, step: int) -> None:
        if not seq:
            return
        self.exec.bottom_logical_angle = self.pose.bottom_logical_angle

        def on_atom(kind: str, arg: str) -> None:
            self.pose.apply_one(kind, arg)
            self.dashboard.cube_moved(self.pose)

        try:
            self.exec.run(
                seq, on_atom=on_atom,
                on_step_start=lambda offset: self.dashboard.action_started(step, offset),
                on_motion=self.dashboard.start_motion if self.dashboard.state else None,
            )
        finally:
            self.dashboard.sequence_finished()
        if self.exec.bottom_logical_angle != self.pose.bottom_logical_angle:
            raise RobotError("姿态不同步", "内部错误，已停止")

    def show_error(self, err: RobotError) -> None:
        self.servo.clear_halt()
        try:
            self.exec.goto_cover("open")
        except Exception:
            try:
                self.servo.detach()
            except Exception:
                pass
        self.dashboard.show_error(err.title, err.hint)

    def shutdown(self) -> None:
        self.servo.detach()
        self.camera.close()


def run_session(
    publish, isClosedEvent: Event, *, port: str | None = None, seed: int | None = None,
    exposure: int | None = None,
) -> None:
    dashboard = Dashboard(publish)
    try:
        _run_robot(dashboard, isClosedEvent, port=port, seed=seed, exposure=exposure)
    except RobotError as err:
        dashboard.show_error(err.title, err.hint)
    except (Exception, SystemExit) as err:
        dashboard.show_error("启动或运行失败", str(err))
        print(err)


def _run_robot(
    ui: Dashboard,
    isClosedEvent: Event,
    *,
    port: str | None = None,
    seed: int | None = None,
    exposure: int | None = None,
) -> None:
    """初始化真机或模拟器，启动演示会话。"""
    virtual = port is None
    link = SimLink() if virtual else SerialLink(port)
    try:
        link.open()
        servo = LinkServo(link)
        if virtual:
            calib = Calib.load()
            camera = SimCamera()
        else:
            fw, robot_id = servo.ping()
            path = config_path(robot_id)
            print(f"固件 {fw}，配置 configs/{path.name}")
            ui.status("开机自检", f"加载 configs/{path.name}")
            calib = Calib.load(path)
            if not calib.confirmed:
                raise RobotError("标定未完成", f"请完成 configs/{path.name} 标定后将 confirmed 改成 true")
            camera_cap = open_camera(calib.camera.name, exposure)

            class _Cap:
                def read(self):
                    return read_frame(camera_cap)

                def close(self):
                    camera_cap.release()

            camera = _Cap()

        session = Session(servo, camera, ui, calib, virtual=virtual, seed=seed, isClosedEvent=isClosedEvent)
        session.run()
    finally:
        link.close()
