from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from .solver import AssemblySolution, SolverConfig, solve_puzzle
from .vision import VisionResult, analyse_frame, save_detection_debug


@dataclass(frozen=True)
class ControllerConfig:
    debug_dir: str | Path = "controller_output"
    pick_retries: int = 3
    retry_delay_s: float = 0.06
    solver: SolverConfig = SolverConfig()


@dataclass
class ControllerResult:
    vision: VisionResult
    solution: AssemblySolution
    commands: list[dict[str, Any]]
    judge: dict[str, Any]
    elapsed_s: float
    debug_dir: Path


class PuzzleController:
    """Independent camera-to-motion pipeline.

    The class intentionally receives only a camera and a motion interface.  It
    cannot access simulator scene state, piece identities, or target poses.
    """

    def __init__(
        self,
        camera: Any,
        motion: Any,
        config: ControllerConfig | None = None,
        log: Callable[[str], None] | None = print,
    ):
        self.camera = camera
        self.motion = motion
        self.config = config or ControllerConfig()
        self.log = log or (lambda _message: None)

    @staticmethod
    def _error_code(error: Exception) -> str:
        return str(getattr(error, "code", ""))

    def _pick_with_retry(self, x_mm: float, y_mm: float) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(1, self.config.pick_retries + 1):
            try:
                return self.motion.pick(x_mm, y_mm)
            except Exception as error:
                last_error = error
                if (
                    self._error_code(error) not in {"pick_failed", "pick_missed"}
                    or attempt >= self.config.pick_retries
                ):
                    raise
                self.log(
                    f"抓取受干扰，第 {attempt} 次未成功，正在重试：{error}"
                )
                time.sleep(self.config.retry_delay_s)
        assert last_error is not None
        raise last_error

    def run(self) -> ControllerResult:
        started_at = time.monotonic()
        debug_dir = Path(self.config.debug_dir).resolve()
        debug_dir.mkdir(parents=True, exist_ok=True)

        self.log("1/4 相机拍照")
        frame = self.camera.read()
        if isinstance(frame, Image.Image):
            frame.convert("RGB").save(debug_dir / "camera_input.png")

        self.log("2/4 识别碎片轮廓与图案")
        vision = analyse_frame(frame)
        save_detection_debug(vision, debug_dir / "vision_detection.png")
        self.log(
            f"识别到 {len(vision.pieces)} 片，类型：{vision.piece_style}"
        )

        self.log("3/4 搜索矩形拼接方案")
        solution = solve_puzzle(vision, self.config.solver)
        self.log(
            "求解完成："
            f"{solution.width_mm:.1f} × {solution.height_mm:.1f} mm，"
            f"估计覆盖率 {solution.coverage * 100:.2f}%"
        )

        commands: list[dict[str, Any]] = []
        # The scaffold preserves execution wiring but deliberately provides no
        # task-specific motion-order strategy.
        for command_index, piece in enumerate(vision.pieces, start=1):
            target = solution.target_centroid(piece)
            angle_delta = solution.placements[piece.piece_id].transform.angle_deg
            self.log(
                f"移动 {command_index}/{len(vision.pieces)}："
                f"({piece.centroid_mm[0]:.1f}, {piece.centroid_mm[1]:.1f}) → "
                f"({target[0]:.1f}, {target[1]:.1f})，旋转 {angle_delta:.1f}°"
            )
            pick_result = self._pick_with_retry(*piece.centroid_mm)
            place_result = self.motion.place(
                target[0],
                target[1],
                angle_delta,
                angle_mode="delta",
            )
            commands.append(
                {
                    "piece_id": piece.piece_id,
                    "pick_mm": list(piece.centroid_mm),
                    "place_mm": list(target),
                    "angle_delta_deg": angle_delta,
                    "pick_result": pick_result,
                    "place_result": place_result,
                }
            )

        self.log("4/4 发送完成信号，等待裁判")
        judge = self.motion.finish()
        elapsed_s = time.monotonic() - started_at
        report = {
            "elapsed_s": elapsed_s,
            "piece_style": vision.piece_style,
            "piece_count": len(vision.pieces),
            "solution": {
                "width_mm": solution.width_mm,
                "height_mm": solution.height_mm,
                "coverage": solution.coverage,
                "overlap_mm2": solution.overlap_mm2,
                "edge_residual_mm": solution.edge_residual_mm,
                "pattern_score": solution.pattern_score,
                "nodes_visited": solution.nodes_visited,
                "placements": {
                    str(piece_id): asdict(placement)
                    for piece_id, placement in solution.placements.items()
                },
            },
            "commands": commands,
            "judge": judge,
        }
        (debug_dir / "run_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        if judge.get("success") is None:
            self.log("完成信号已发送，等待现场裁判。")
        else:
            self.log(
                f"裁判完成：{'成功' if judge.get('success') else '未通过'}，"
                f"得分 {judge.get('score', {}).get('total', '?')}/"
                f"{judge.get('score', {}).get('maximum', '?')}"
            )
        return ControllerResult(
            vision=vision,
            solution=solution,
            commands=commands,
            judge=judge,
            elapsed_s=elapsed_s,
            debug_dir=debug_dir,
        )
