from __future__ import annotations

import json
import socketserver
import threading
from typing import Any

from .core import PuzzleSimulator, SimulationError


PROTOCOL_VERSION = 1


def dispatch(simulator: PuzzleSimulator, request: dict[str, Any]) -> Any:
    operation = request.get("op")
    if operation == "ping":
        return {"protocol_version": PROTOCOL_VERSION, "device": "e-puzzle-simulator"}
    if operation == "camera.capture":
        return simulator.capture()
    if operation == "run.start":
        return simulator.start()
    if operation == "motion.pick":
        return simulator.pick(request["x_mm"], request["y_mm"])
    if operation == "motion.place":
        return simulator.place(
            request["x_mm"],
            request["y_mm"],
            request.get("angle_deg", 0.0),
            request.get("angle_mode", "absolute"),
        )
    if operation == "run.finish":
        return simulator.finish()
    if operation == "state.get":
        return simulator.state()
    if operation == "scene.reset":
        return simulator.reset(
            seed=request.get("seed"),
            mode=request.get("mode"),
            interference=request.get("interference"),
            interferences=request.get("interferences"),
            paper_orientation=request.get("paper_orientation"),
            paper_color=request.get("paper_color"),
            divider_color=request.get("divider_color"),
            table_color=request.get("table_color"),
            piece_count=request.get("piece_count"),
            time_limit_s=request.get("time_limit_s"),
        )
    raise SimulationError("unknown_operation", f"不支持的设备操作: {operation!r}")


class _BridgeRequestHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        while True:
            line = self.rfile.readline(1024 * 1024)
            if not line:
                return
            try:
                request = json.loads(line.decode("utf-8"))
                if not isinstance(request, dict):
                    raise SimulationError("invalid_request", "请求必须是 JSON 对象。")
                result = dispatch(self.server.simulator, request)  # type: ignore[attr-defined]
                response = {"ok": True, "result": result}
            except SimulationError as error:
                response = {
                    "ok": False,
                    "error": {"code": error.code, "message": error.message},
                }
            except (KeyError, TypeError, ValueError) as error:
                response = {
                    "ok": False,
                    "error": {
                        "code": "invalid_request",
                        "message": f"请求参数错误: {error}",
                    },
                }
            except Exception as error:  # pragma: no cover - defensive boundary
                response = {
                    "ok": False,
                    "error": {
                        "code": "internal_error",
                        "message": f"仿真平台内部错误: {error}",
                    },
                }
            payload = json.dumps(response, ensure_ascii=False, separators=(",", ":"))
            self.wfile.write(payload.encode("utf-8") + b"\n")
            self.wfile.flush()


class _ThreadingBridgeServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        simulator: PuzzleSimulator,
    ):
        self.simulator = simulator
        super().__init__(server_address, _BridgeRequestHandler)


class DeviceBridge:
    def __init__(
        self,
        simulator: PuzzleSimulator,
        host: str = "127.0.0.1",
        port: int = 9909,
    ):
        self._server = _ThreadingBridgeServer((host, port), simulator)
        self._thread: threading.Thread | None = None

    @property
    def address(self) -> tuple[str, int]:
        host, port = self._server.server_address[:2]
        return str(host), int(port)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="puzzle-device-bridge",
            daemon=True,
        )
        self._thread.start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        if self._thread:
            self._thread.join(timeout=2.0)
