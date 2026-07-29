from __future__ import annotations

import json
import socket
from pathlib import Path
from typing import Any

from PIL import Image


class DeviceError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class _Transport:
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 9909,
        timeout_s: float = 5.0,
    ):
        self.host = host
        self.port = int(port)
        self.timeout_s = float(timeout_s)

    def request(self, operation: str, **parameters: Any) -> Any:
        request = {"op": operation, **parameters}
        payload = json.dumps(request, ensure_ascii=False, separators=(",", ":"))
        with socket.create_connection(
            (self.host, self.port),
            timeout=self.timeout_s,
        ) as connection:
            connection.settimeout(self.timeout_s)
            connection.sendall(payload.encode("utf-8") + b"\n")
            reader = connection.makefile("rb")
            line = reader.readline(1024 * 1024)
        if not line:
            raise DeviceError("no_response", "仿真设备桥接没有返回数据。")
        response = json.loads(line.decode("utf-8"))
        if not response.get("ok"):
            error = response.get("error") or {}
            raise DeviceError(
                str(error.get("code", "device_error")),
                str(error.get("message", "未知设备错误")),
            )
        return response["result"]


class SimCamera:
    """仿真相机适配器。

    独立算法只依赖 read()。迁移到 MaixCam 时，用真实相机适配器替换本类即可。
    """

    def __init__(self, transport: _Transport):
        self._transport = transport
        self.last_capture: dict[str, Any] | None = None

    def read(self) -> Image.Image:
        self.last_capture = self._transport.request("camera.capture")
        image_path = Path(self.last_capture["path"])
        with Image.open(image_path) as image:
            return image.convert("RGB").copy()

    def read_path(self) -> Path:
        self.last_capture = self._transport.request("camera.capture")
        return Path(self.last_capture["path"])


class SimMotion:
    """仿真执行机构适配器，坐标为 A4 左上角毫米坐标。"""

    def __init__(self, transport: _Transport):
        self._transport = transport

    def pick(self, x_mm: float, y_mm: float) -> dict[str, Any]:
        return self._transport.request("motion.pick", x_mm=x_mm, y_mm=y_mm)

    def place(
        self,
        x_mm: float,
        y_mm: float,
        angle_deg: float = 0.0,
        angle_mode: str = "absolute",
    ) -> dict[str, Any]:
        return self._transport.request(
            "motion.place",
            x_mm=x_mm,
            y_mm=y_mm,
            angle_deg=angle_deg,
            angle_mode=angle_mode,
        )

    def finish(self) -> dict[str, Any]:
        return self._transport.request("run.finish")


class SimPlatform:
    """创建与真实设备同形态的 camera / motion 接口。"""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 9909,
        timeout_s: float = 5.0,
    ):
        self._transport = _Transport(host, port, timeout_s)
        self.camera = SimCamera(self._transport)
        self.motion = SimMotion(self._transport)

    def ping(self) -> dict[str, Any]:
        return self._transport.request("ping")

    def start(self) -> dict[str, Any]:
        return self._transport.request("run.start")

    def reset(
        self,
        seed: int | None = None,
        *,
        mode: str | None = None,
        interference: str | None = None,
        interferences: list[str] | tuple[str, ...] | None = None,
        paper_orientation: str | None = None,
        paper_color: str | None = None,
        divider_color: str | None = None,
        table_color: str | None = None,
        piece_count: int | None = None,
        time_limit_s: float | None = None,
    ) -> dict[str, Any]:
        parameters: dict[str, Any] = {}
        if seed is not None:
            parameters["seed"] = seed
        if mode is not None:
            parameters["mode"] = mode
        if interference is not None:
            parameters["interference"] = interference
        if interferences is not None:
            parameters["interferences"] = list(interferences)
        if paper_orientation is not None:
            parameters["paper_orientation"] = paper_orientation
        if paper_color is not None:
            parameters["paper_color"] = paper_color
        if divider_color is not None:
            parameters["divider_color"] = divider_color
        if table_color is not None:
            parameters["table_color"] = table_color
        if piece_count is not None:
            parameters["piece_count"] = piece_count
        if time_limit_s is not None:
            parameters["time_limit_s"] = time_limit_s
        return self._transport.request("scene.reset", **parameters)

    def debug_state(self) -> dict[str, Any]:
        return self._transport.request("state.get")
