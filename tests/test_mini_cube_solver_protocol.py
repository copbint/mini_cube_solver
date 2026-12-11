"""src.protocol：命令校验、构造与状态解析。"""
import json

import pytest

from src import protocol


class TestValidate:
    @pytest.mark.parametrize("cmd", [
        "PING", "VER", "STATUS", "STREAM 0", "STREAM 1",
        "MOV b 0", "MOV t 270", "MOV b 135.5", "MOV t 90 120", "MOV b 45.25 360",
        "STOP", "STOP b", "STOP t",
        "ATTACH b", "ATTACH t", "ATTACH all", "DETACH b", "DETACH all",
    ])
    def test_ok(self, cmd):
        assert protocol.validate(cmd) == cmd

    @pytest.mark.parametrize("cmd", [
        "", "FOO", "MOV", "MOV x 90", "MOV b", "MOV b -5",
        "ATTACH", "LED on", "STREAM 2", "STOP all b",
        "MOV b 90; DROP", "PING extra args",
    ])
    def test_bad(self, cmd):
        with pytest.raises(protocol.ProtocolError):
            protocol.validate(cmd)

    def test_angle_out_of_range(self):
        with pytest.raises(protocol.ProtocolError):
            protocol.validate("MOV b 271")

    def test_speed_out_of_range(self):
        with pytest.raises(protocol.ProtocolError):
            protocol.validate("MOV b 90 900")

    def test_normalize_whitespace(self):
        assert protocol.validate("  MOV   b   90  ") == "MOV b 90"


class TestBuilders:
    def test_move(self):
        assert protocol.cmd_move("b", 90) == "MOV b 90.0"
        assert protocol.cmd_move("t", 45.5, 200) == "MOV t 45.5 200"

    def test_stop(self):
        assert protocol.cmd_stop() == "STOP"
        assert protocol.cmd_stop("b") == "STOP b"

    def test_attach(self):
        assert protocol.cmd_attach(None, True) == "ATTACH all"
        assert protocol.cmd_attach("t", False) == "DETACH t"


SAMPLE = {
    "t": "status", "fw": "0.1.0", "up": 12345, "hz": 480,
    "s": {
        "b": {"att": 1, "pos": 90.2, "tgt": 135.0, "spd": 120, "us": 1168, "mov": 1},
        "t": {"att": 0, "pos": 135.0, "tgt": 135.0, "spd": 120, "us": 1500, "mov": 0},
    },
}


class TestParse:
    def test_parse_event(self):
        kind, d = protocol.parse_event(json.dumps(SAMPLE))
        assert kind == "status"
        assert d["fw"] == "0.1.0"

    def test_parse_event_garbage(self):
        assert protocol.parse_event("not json") is None
        assert protocol.parse_event("[1,2]") is None
        assert protocol.parse_event("") is None

    def test_status_from_json(self):
        st = protocol.Status.from_json(SAMPLE)
        assert st.fw == "0.1.0"
        assert st.uptime_ms == 12345
        assert st.loop_hz == 480
        b = st.servos["b"]
        assert b.attached and b.moving
        assert b.pos == 90.2 and b.tgt == 135.0
        assert b.us == 1168
        t = st.servos["t"]
        assert not t.attached and not t.moving
        assert st.raw is SAMPLE
