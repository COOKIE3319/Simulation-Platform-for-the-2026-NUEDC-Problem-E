from __future__ import annotations

import json
import mimetypes
import subprocess
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .core import PuzzleSimulator, SimulationError


class ControllerProcessManager:
    """Run the independent controller as a real background process."""

    def __init__(
        self,
        project_dir: str | Path,
        device_host: str,
        device_port: int,
    ):
        self.project_dir = Path(project_dir).resolve()
        self.device_host = str(device_host)
        self.device_port = int(device_port)
        self.output_dir = self.project_dir / "independent_program" / "output" / "web_latest"
        self.log_path = self.project_dir / "runtime" / "controller.log"
        self._lock = threading.RLock()
        self._process: subprocess.Popen | None = None
        self._monitor_thread: threading.Thread | None = None
        self._phase = "idle"
        self._started_at: float | None = None
        self._finished_at: float | None = None
        self._exit_code: int | None = None
        self._message = "等待一键运行"
        self._run_id = 0

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._process is not None and self._process.poll() is None

    def _tail(self, line_count: int = 12) -> list[str]:
        try:
            lines = self.log_path.read_text(
                encoding="utf-8",
                errors="replace",
            ).splitlines()
        except FileNotFoundError:
            return []
        return lines[-line_count:]

    def status(self) -> dict[str, Any]:
        with self._lock:
            if self._started_at is None:
                elapsed = 0.0
            else:
                end = (
                    self._finished_at
                    if self._finished_at is not None
                    else time.monotonic()
                )
                elapsed = max(0.0, end - self._started_at)
            return {
                "phase": self._phase,
                "running": self.is_running,
                "message": self._message,
                "run_id": self._run_id,
                "elapsed_s": round(elapsed, 3),
                "exit_code": self._exit_code,
                "log_path": str(self.log_path),
                "report_path": str(self.output_dir / "run_report.json"),
                "log_tail": self._tail(),
            }

    def _monitor(self, process: subprocess.Popen, run_id: int) -> None:
        exit_code = process.wait()
        with self._lock:
            if process is not self._process or run_id != self._run_id:
                return
            self._exit_code = exit_code
            self._finished_at = time.monotonic()
            if exit_code == 0:
                self._phase = "succeeded"
                self._message = "独立程序完成，裁判通过"
            else:
                self._phase = "failed"
                self._message = (
                    "独立程序已结束，但裁判未通过"
                    if exit_code == 2
                    else f"独立程序异常退出（退出码 {exit_code}）"
                )

    def start(self, simulator: PuzzleSimulator) -> dict[str, Any]:
        with self._lock:
            if self.is_running:
                raise SimulationError(
                    "controller_running",
                    "独立程序正在运行，请等待本轮完成。",
                )
            script = self.project_dir / "independent_program" / "run_sim.py"
            if not script.is_file():
                raise SimulationError(
                    "controller_missing",
                    f"找不到独立程序入口: {script}",
                )

            simulator.start()
            self.output_dir.mkdir(parents=True, exist_ok=True)
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            log_handle = self.log_path.open("w", encoding="utf-8")
            command = [
                sys.executable,
                "-u",
                str(script),
                "--no-reset",
                "--host",
                self.device_host,
                "--port",
                str(self.device_port),
                "--debug-dir",
                str(self.output_dir),
            ]
            try:
                process = subprocess.Popen(
                    command,
                    cwd=str(self.project_dir),
                    stdout=log_handle,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
            except Exception:
                log_handle.close()
                raise
            log_handle.close()

            self._run_id += 1
            self._process = process
            self._phase = "running"
            self._started_at = time.monotonic()
            self._finished_at = None
            self._exit_code = None
            self._message = "独立程序已启动，正在拍照和求解"
            self._monitor_thread = threading.Thread(
                target=self._monitor,
                args=(process, self._run_id),
                name="puzzle-independent-controller",
                daemon=True,
            )
            self._monitor_thread.start()
            return self.status()

    def close(self) -> None:
        with self._lock:
            process = self._process
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2.0)
        if self._monitor_thread:
            self._monitor_thread.join(timeout=2.0)


class _WebRequestHandler(BaseHTTPRequestHandler):
    server_version = "EPuzzleSimulator/1.0"

    @property
    def simulator(self) -> PuzzleSimulator:
        return self.server.simulator  # type: ignore[attr-defined]

    @property
    def static_dir(self) -> Path:
        return self.server.static_dir  # type: ignore[attr-defined]

    @property
    def controller_manager(self) -> ControllerProcessManager | None:
        return self.server.controller_manager  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_bytes(
        self,
        payload: bytes,
        content_type: str,
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def _send_json(
        self,
        value: Any,
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        payload = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
        self._send_bytes(payload, "application/json; charset=utf-8", status)

    def _read_json(self) -> dict[str, Any]:
        content_length = int(self.headers.get("Content-Length", "0"))
        if content_length > 1024 * 1024:
            raise SimulationError("payload_too_large", "请求体过大。")
        if content_length == 0:
            return {}
        value = json.loads(self.rfile.read(content_length).decode("utf-8"))
        if not isinstance(value, dict):
            raise SimulationError("invalid_request", "请求体必须是 JSON 对象。")
        return value

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/state":
            result = self.simulator.state()
            result["controller"] = (
                self.controller_manager.status()
                if self.controller_manager is not None
                else {
                    "phase": "unavailable",
                    "running": False,
                    "message": "未配置独立程序",
                    "log_tail": [],
                }
            )
            self._send_json({"ok": True, "result": result})
            return
        if path == "/api/camera.png":
            payload = self.simulator.camera_path.read_bytes()
            self._send_bytes(payload, "image/png")
            return
        if path in {"/", "/index.html"}:
            payload = (self.static_dir / "index.html").read_bytes()
            self._send_bytes(payload, "text/html; charset=utf-8")
            return

        candidate = (self.static_dir / path.lstrip("/")).resolve()
        if self.static_dir not in candidate.parents or not candidate.is_file():
            self._send_json(
                {"ok": False, "error": {"code": "not_found", "message": "资源不存在。"}},
                HTTPStatus.NOT_FOUND,
            )
            return
        content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        self._send_bytes(candidate.read_bytes(), content_type)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            payload = self._read_json()
            if path == "/api/controller/run":
                if self.controller_manager is None:
                    raise SimulationError(
                        "controller_unavailable",
                        "服务器未配置独立程序。",
                    )
                result = self.controller_manager.start(self.simulator)
            elif (
                self.controller_manager is not None
                and self.controller_manager.is_running
            ):
                raise SimulationError(
                    "controller_running",
                    "独立程序正在运行，当前禁止重置或发送手动动作。",
                )
            elif path == "/api/reset":
                result = self.simulator.reset(
                    seed=payload.get("seed"),
                    mode=payload.get("mode"),
                    interference=payload.get("interference"),
                    interferences=payload.get("interferences"),
                    paper_orientation=payload.get("paper_orientation"),
                    paper_color=payload.get("paper_color"),
                    divider_color=payload.get("divider_color"),
                    table_color=payload.get("table_color"),
                    piece_count=payload.get("piece_count"),
                    time_limit_s=payload.get("time_limit_s"),
                )
            elif path == "/api/start":
                result = self.simulator.start()
            elif path == "/api/capture":
                result = self.simulator.capture()
            elif path == "/api/pick":
                result = self.simulator.pick(payload["x_mm"], payload["y_mm"])
            elif path == "/api/place":
                result = self.simulator.place(
                    payload["x_mm"],
                    payload["y_mm"],
                    payload.get("angle_deg", 0.0),
                    payload.get("angle_mode", "absolute"),
                )
            elif path == "/api/finish":
                result = self.simulator.finish()
            else:
                raise SimulationError("not_found", "接口不存在。")
            self._send_json({"ok": True, "result": result})
        except SimulationError as error:
            status = (
                HTTPStatus.NOT_FOUND
                if error.code == "not_found"
                else HTTPStatus.BAD_REQUEST
            )
            self._send_json(
                {
                    "ok": False,
                    "error": {"code": error.code, "message": error.message},
                },
                status,
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
            self._send_json(
                {
                    "ok": False,
                    "error": {
                        "code": "invalid_request",
                        "message": f"请求参数错误: {error}",
                    },
                },
                HTTPStatus.BAD_REQUEST,
            )


class _SimulatorWebServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        address: tuple[str, int],
        simulator: PuzzleSimulator,
        static_dir: Path,
        controller_manager: ControllerProcessManager | None,
    ):
        self.simulator = simulator
        self.static_dir = static_dir.resolve()
        self.controller_manager = controller_manager
        super().__init__(address, _WebRequestHandler)


class WebConsoleServer:
    def __init__(
        self,
        simulator: PuzzleSimulator,
        static_dir: str | Path,
        host: str = "127.0.0.1",
        port: int = 8765,
        controller_manager: ControllerProcessManager | None = None,
    ):
        self._server = _SimulatorWebServer(
            (host, port),
            simulator,
            Path(static_dir),
            controller_manager,
        )
        self._controller_manager = controller_manager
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
            name="puzzle-web-console",
            daemon=True,
        )
        self._thread.start()

    def close(self) -> None:
        if self._controller_manager is not None:
            self._controller_manager.close()
        self._server.shutdown()
        self._server.server_close()
        if self._thread:
            self._thread.join(timeout=2.0)
