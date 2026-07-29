from __future__ import annotations

from typing import Any


def _encode_frame(fields: list[str]) -> str:
    payload = ",".join(fields)
    checksum = 0
    for value in payload.encode("ascii"):
        checksum ^= value
    return f"${payload}*{checksum:02X}\r\n"


class MaixCamera:
    """Small adapter around ``maix.camera.Camera``.

    No simulator code is imported here.  The vision pipeline receives the
    NumPy RGB array returned by MaixPy.
    """

    def __init__(self, width: int = 960, height: int = 1280):
        from maix import camera

        self._camera = camera.Camera(width, height)

    def read(self) -> Any:
        frame = self._camera.read()
        if hasattr(frame, "to_numpy"):
            return frame.to_numpy()
        return frame


class MaixUartMotion:
    """Send coordinate/action commands to an ESP32-S3 over UART1.

    Frame examples::

        $PUZZLE,PICK,105.20,63.80*CS
        $PUZZLE,PLACE,105.00,220.00,-37.50,DELTA*CS
        $PUZZLE,FINISH*CS
    """

    def __init__(self, baudrate: int = 115200):
        from maix import err, pinmap, uart

        err.check_raise(
            pinmap.set_pin_function("A19", "UART1_TX"),
            "Failed to set UART1 TX",
        )
        err.check_raise(
            pinmap.set_pin_function("A18", "UART1_RX"),
            "Failed to set UART1 RX",
        )
        self._uart = uart.UART("/dev/ttyS1", baudrate)

    def _send(self, fields: list[str]) -> dict[str, Any]:
        frame = _encode_frame(fields)
        self._uart.write_str(frame)
        return {"sent": True, "frame": frame.strip()}

    def pick(self, x_mm: float, y_mm: float) -> dict[str, Any]:
        return self._send(["PUZZLE", "PICK", f"{x_mm:.2f}", f"{y_mm:.2f}"])

    def place(
        self,
        x_mm: float,
        y_mm: float,
        angle_deg: float = 0.0,
        angle_mode: str = "absolute",
    ) -> dict[str, Any]:
        return self._send(
            [
                "PUZZLE",
                "PLACE",
                f"{x_mm:.2f}",
                f"{y_mm:.2f}",
                f"{angle_deg:.2f}",
                angle_mode.upper(),
            ]
        )

    def finish(self) -> dict[str, Any]:
        result = self._send(["PUZZLE", "FINISH"])
        result.update(
            {
                "success": None,
                "finish_signal_sent": True,
                "score": {},
            }
        )
        return result
