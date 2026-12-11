"""舵机控制面板：本地 Web 服务（标准库实现，无额外依赖）。

- GET  /            面板页面
- GET  /api/state   当前状态快照
- GET  /api/ports   可用串口列表
- POST /api/cmd     {"cmd": "MOV b 90"} 下发命令（白名单校验）
- POST /api/connect {"port": "COM5"} 或 {"sim": true}
- POST /api/disconnect
- GET  /events      SSE 实时状态流（约 10 Hz）

启动：python -m servo_panel [--port COM5 | --sim] [--http-port 8321] [--no-browser]
"""
from __future__ import annotations

import argparse
import json
import threading
import time
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from . import __version__, link as link_mod
from . import protocol

STATIC_DIR = Path(__file__).resolve().parent / "static"
LOG_LIMIT = 200


class Panel:
    """持有链路与共享状态；后台线程读取事件、定期 PING 测延迟。"""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.link = None
        self.running = True
        self.status: protocol.Status | None = None
        self.fw = ""
        self.latency_ms: float | None = None
        self._ping_t0: float | None = None
        self.stats = {"rx": 0, "tx": 0, "err": 0}
        self.log: deque[dict] = deque(maxlen=LOG_LIMIT)
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    # ---- 日志 ----
    def _add_log(self, direction: str, text: str) -> None:
        with self.lock:
            self.log.append({"ts": time.time(), "dir": direction, "text": text})

    # ---- 连接管理 ----
    def connect(self, port: str | None = None, sim: bool = False) -> dict:
        with self.lock:
            self._close_link_locked()
            try:
                if sim:
                    new = link_mod.SimLink()
                else:
                    new = link_mod.SerialLink(port)
                new.open()
                self.link = new
                self.status = None
                self.latency_ms = None
                self.fw = ""
            except Exception as e:  # noqa: BLE001
                return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        self._add_log("sys", f"已连接 {new.name}:{new.port}")
        self.send("PING")
        self.send("STREAM 1")
        return {"ok": True, "port": new.port, "sim": new.sim}

    def disconnect(self) -> None:
        with self.lock:
            self._close_link_locked()
        self._add_log("sys", "已断开")

    def _close_link_locked(self) -> None:
        if self.link is not None:
            try:
                self.link.close()
            except Exception:
                pass
            self.link = None

    # ---- 收发 ----
    def send(self, cmd: str) -> dict:
        cmd = protocol.validate(cmd)  # 非法命令抛 ProtocolError
        with self.lock:
            lk = self.link
        if lk is None or not lk.connected:
            return {"ok": False, "error": "未连接"}
        try:
            lk.send(cmd)
        except Exception as e:  # noqa: BLE001
            with self.lock:
                self.stats["err"] += 1
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        with self.lock:
            self.stats["tx"] += 1
            if cmd == "PING":
                self._ping_t0 = time.monotonic()
        self._add_log("tx", cmd)
        return {"ok": True}

    def _read_loop(self) -> None:
        while self.running:
            with self.lock:
                lk = self.link
            if lk is None or not lk.connected:
                time.sleep(0.05)
                continue
            try:
                events = lk.poll()
            except Exception:
                events = []
            for line in events:
                parsed = protocol.parse_event(line)
                if parsed is None:
                    continue
                kind, d = parsed
                with self.lock:
                    self.stats["rx"] += 1
                if kind == "status":
                    st = protocol.Status.from_json(d)
                    with self.lock:
                        self.status = st
                        self.fw = st.fw
                    # status 每 100ms 一条，不写日志，避免刷屏
                elif kind == "pong":
                    lat: float | None = None
                    with self.lock:
                        self.fw = str(d.get("fw", ""))
                        if self._ping_t0 is not None:
                            self.latency_ms = (time.monotonic() - self._ping_t0) * 1000
                            self._ping_t0 = None
                        lat = self.latency_ms
                    self._add_log("rx", f"pong fw={d.get('fw')}" + (f" {lat:.1f}ms" if lat is not None else ""))
                else:
                    self._add_log("rx", line[:160])
            time.sleep(0.005)
        # 退出前断开
        with self.lock:
            self._close_link_locked()

    def _ping_loop(self) -> None:
        """定期 PING 测延迟 + 校时。"""
        while self.running:
            time.sleep(2.0)
            with self.lock:
                lk = self.link
            if lk is not None and lk.connected:
                try:
                    self.send("PING")
                except protocol.ProtocolError:
                    pass

    # ---- 快照 ----
    def snapshot(self) -> dict:
        with self.lock:
            lk = self.link
            st = self.status
            snap = {
                "link": {
                    "connected": bool(lk and lk.connected),
                    "sim": bool(lk and lk.sim),
                    "port": lk.port if lk else None,
                    "baud": lk.baud if lk else None,
                    "fw": self.fw,
                    "latency_ms": round(self.latency_ms, 1) if self.latency_ms is not None else None,
                },
                "status": st.raw if st else None,
                "stats": dict(self.stats),
                "log": list(self.log)[-60:],
                "panel_version": __version__,
            }
        return snap


class Handler(BaseHTTPRequestHandler):
    panel: Panel  # 由 serve() 注入到类属性
    server_version = f"CubeBotPanel/{__version__}"

    def log_message(self, fmt, *args):  # 静默访问日志
        pass

    def _send_json(self, obj, code: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return {}

    def do_GET(self):  # noqa: N802
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            html = (STATIC_DIR / "servo_panel.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        elif path == "/api/state":
            self._send_json(self.panel.snapshot())
        elif path == "/api/ports":
            ports = link_mod.list_ports()
            self._send_json({"ports": ports, "selected": link_mod.auto_detect_port(ports)})
        elif path == "/events":
            self._sse()
        else:
            self._send_json({"error": "not found"}, 404)

    def do_POST(self):  # noqa: N802
        path = urlparse(self.path).path
        body = self._read_body()
        if path == "/api/cmd":
            cmd = str(body.get("cmd", ""))
            try:
                result = self.panel.send(cmd)
            except protocol.ProtocolError as e:
                result = {"ok": False, "error": str(e)}
            self._send_json(result, 200 if result.get("ok") else 400)
        elif path == "/api/connect":
            self._send_json(self.panel.connect(port=body.get("port"), sim=bool(body.get("sim"))))
        elif path == "/api/disconnect":
            self.panel.disconnect()
            self._send_json({"ok": True})
        else:
            self._send_json({"error": "not found"}, 404)

    def _sse(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            while True:
                payload = "data: " + json.dumps(self.panel.snapshot(), ensure_ascii=False) + "\n\n"
                self.wfile.write(payload.encode("utf-8"))
                self.wfile.flush()
                time.sleep(0.1)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass


def serve(panel: Panel, http_port: int = 8321, open_browser: bool = True) -> None:
    Handler.panel = panel
    threading.Thread(target=panel._ping_loop, daemon=True).start()
    httpd = ThreadingHTTPServer(("127.0.0.1", http_port), Handler)
    httpd.daemon_threads = True
    url = f"http://127.0.0.1:{http_port}/"
    print(f"舵机控制面板: {url}  (Ctrl+C 退出)")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n退出中…")
    finally:
        panel.running = False
        panel.disconnect()
        httpd.shutdown()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m servo_panel", description="src 舵机控制面板")
    ap.add_argument("--port", help="Arduino 串口，如 COM5；缺省自动探测")
    ap.add_argument("--sim", action="store_true", help="模拟模式（不连硬件）")
    ap.add_argument("--http-port", type=int, default=8321, help="面板 HTTP 端口，默认 8321")
    ap.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    args = ap.parse_args(argv)

    panel = Panel()
    if args.sim:
        print("模拟模式：不连接硬件")
        panel.connect(sim=True)
    else:
        result = panel.connect(port=args.port)
        if result.get("ok"):
            print(f"已连接串口 {result['port']}")
        else:
            print(f"连接失败：{result.get('error')}")
            print("提示：确认 Nano 已插好、固件已烧录；或用 --sim 先体验面板")
    serve(panel, http_port=args.http_port, open_browser=not args.no_browser)


if __name__ == "__main__":
    main()
