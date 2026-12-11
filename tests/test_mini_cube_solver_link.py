"""src.link.SimLink：模拟固件行为（无硬件即可测试面板全链路）。"""
import json
import time

import pytest

from src.link import SimLink


def collect(link, seconds=0.05):
    """在给定时间内持续 poll，返回所有事件。"""
    events = []
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        events.extend(link.poll())
        time.sleep(0.01)
    return events


def wait_done(link, servo, timeout=3.0):
    """等待某舵机的 done 事件。"""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        for line in link.poll():
            d = json.loads(line)
            if d.get("t") == "done" and d.get("s") == servo:
                return d
        time.sleep(0.01)
    raise TimeoutError(f"等待 {servo} done 超时")


def last_status(link, seconds=0.15):
    st = None
    for line in collect(link, seconds):
        d = json.loads(line)
        if d.get("t") == "status":
            st = d
    return st


@pytest.fixture()
def link():
    lk = SimLink()
    lk.open()
    yield lk
    lk.close()


def test_open_emits_hello_and_status(link):
    events = collect(link)
    kinds = [json.loads(e)["t"] for e in events]
    assert "hello" in kinds
    assert "status" in kinds


def test_ping_pong(link):
    link.send("PING")
    events = [json.loads(e) for e in collect(link)]
    assert any(d["t"] == "pong" for d in events)


def test_attach_move_done(link):
    link.send("ATTACH b")
    link.send("MOV b 90 720")  # 高速，测试不用等太久
    d = wait_done(link, "b")
    assert d["pos"] == pytest.approx(90.0, abs=0.2)
    st = last_status(link)
    assert st["s"]["b"]["att"] == 1
    assert st["s"]["b"]["pos"] == pytest.approx(90.0, abs=0.2)
    assert st["s"]["b"]["mov"] == 0


def test_smooth_motion_takes_time(link):
    """120°/s 走 60° 应约 0.5s，不应瞬移。"""
    link.send("ATTACH t")
    st0 = last_status(link)
    start = st0["s"]["t"]["pos"]
    link.send(f"MOV t {start + 60:.1f} 120")
    time.sleep(0.1)
    mid = last_status(link)["s"]["t"]["pos"]
    assert mid < start + 60  # 还在路上
    wait_done(link, "t")


def test_stop_halts(link):
    link.send("ATTACH b")
    link.send("MOV b 0 30")  # 慢速
    time.sleep(0.15)
    link.send("STOP b")
    st = last_status(link)
    pos = st["s"]["b"]["pos"]
    time.sleep(0.15)
    st2 = last_status(link)
    assert st2["s"]["b"]["pos"] == pytest.approx(pos, abs=0.5)
    assert st2["s"]["b"]["mov"] == 0


def test_detach_ignores_move(link):
    link.send("DETACH all")
    link.send("MOV b 45")
    events = [json.loads(e) for e in collect(link)]
    assert any(d["t"] == "err" for d in events)
    st = last_status(link)
    assert st["s"]["b"]["att"] == 0


def test_invalid_command_err(link):
    link.send("FOO bar")
    events = [json.loads(e) for e in collect(link)]
    assert any(d["t"] == "err" for d in events)


def test_close_stops_events(link):
    link.close()
    assert link.poll() == []
    with pytest.raises(ConnectionError):
        link.send("PING")
