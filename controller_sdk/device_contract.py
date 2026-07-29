from __future__ import annotations

from typing import Any, Protocol


class CameraDevice(Protocol):
    def read(self) -> Any:
        """拍摄并返回一帧图像。"""


class MotionDevice(Protocol):
    def pick(self, x_mm: float, y_mm: float) -> dict[str, Any]:
        """在 A4 毫米坐标中抓取碎片。"""

    def place(
        self,
        x_mm: float,
        y_mm: float,
        angle_deg: float = 0.0,
        angle_mode: str = "absolute",
    ) -> dict[str, Any]:
        """放置碎片；angle_mode 可选择绝对角度或相对当前姿态的增量角。"""

    def finish(self) -> dict[str, Any]:
        """发送完成信号并获取裁判结果。"""
