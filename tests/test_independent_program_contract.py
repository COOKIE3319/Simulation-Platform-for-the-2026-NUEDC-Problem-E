from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image


PROJECT_DIR = Path(__file__).resolve().parents[1]
INDEPENDENT_DIR = PROJECT_DIR / "independent_program"
if str(INDEPENDENT_DIR) not in sys.path:
    sys.path.insert(0, str(INDEPENDENT_DIR))

from puzzle_controller.solver import (  # noqa: E402
    SolveNotImplementedError,
    SolverConfig,
    solve_puzzle,
)
from puzzle_controller.vision import (  # noqa: E402
    Calibration,
    RecognitionNotImplementedError,
    VisionResult,
    analyse_frame,
)


class IndependentProgramContractTests(unittest.TestCase):
    def test_recognition_entrypoint_is_an_explicit_scaffold(self) -> None:
        with self.assertRaisesRegex(
            RecognitionNotImplementedError,
            "Recognition algorithm is not included",
        ):
            analyse_frame(Image.new("RGB", (320, 320), "white"))

    def test_solver_entrypoint_is_an_explicit_scaffold(self) -> None:
        identity = np.eye(3, dtype=np.float64)
        vision = VisionResult(
            image_rgb=np.zeros((1, 1, 3), dtype=np.uint8),
            calibration=Calibration(
                pixel_to_mm_matrix=identity,
                mm_to_pixel_matrix=identity,
                paper_corners_px=[],
                paper_width_mm=210.0,
                paper_height_mm=297.0,
            ),
            pieces=[],
            paper_colour_rgb=(255.0, 255.0, 255.0),
            piece_style="white",
        )
        with self.assertRaisesRegex(
            SolveNotImplementedError,
            "Puzzle-solving algorithm is not included",
        ):
            solve_puzzle(vision, SolverConfig())


if __name__ == "__main__":
    unittest.main()
