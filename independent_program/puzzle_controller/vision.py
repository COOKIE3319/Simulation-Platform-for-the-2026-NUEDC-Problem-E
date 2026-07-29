"""Image-recognition interface for competitors.

The open-source simulator intentionally ships without A4 detection, piece
segmentation, contour extraction or card-feature recognition.  Implement
``analyse_frame`` while preserving the public data contracts below.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from .geometry import Point, Polygon


class RecognitionNotImplementedError(NotImplementedError):
    """Raised until a competitor supplies an image-recognition algorithm."""


@dataclass(frozen=True)
class Calibration:
    """Pixel/A4-millimetre coordinate conversion produced by recognition."""

    pixel_to_mm_matrix: np.ndarray
    mm_to_pixel_matrix: np.ndarray
    paper_corners_px: list[Point]
    paper_width_mm: float
    paper_height_mm: float

    def pixel_to_mm(self, point: Point) -> Point:
        vector = self.pixel_to_mm_matrix @ np.array(
            [point[0], point[1], 1.0],
            dtype=np.float64,
        )
        return float(vector[0] / vector[2]), float(vector[1] / vector[2])

    def mm_to_pixel(self, point: Point) -> Point:
        vector = self.mm_to_pixel_matrix @ np.array(
            [point[0], point[1], 1.0],
            dtype=np.float64,
        )
        return float(vector[0] / vector[2]), float(vector[1] / vector[2])


@dataclass
class PieceObservation:
    """One recognised puzzle piece expressed in A4 millimetres."""

    piece_id: int
    polygon_mm: Polygon
    centroid_mm: Point
    area_mm2: float
    red_points_mm: list[Point]
    dark_points_mm: list[Point]

    @property
    def edge_lengths_mm(self) -> list[float]:
        return [
            math.dist(
                point,
                self.polygon_mm[(index + 1) % len(self.polygon_mm)],
            )
            for index, point in enumerate(self.polygon_mm)
        ]


@dataclass
class VisionResult:
    """Recognition output consumed by the puzzle solver."""

    image_rgb: np.ndarray
    calibration: Calibration
    pieces: list[PieceObservation]
    paper_colour_rgb: tuple[float, float, float]
    piece_style: str


def analyse_frame(frame: Any) -> VisionResult:
    """Recognise the A4 sheet and all puzzle pieces from one camera frame.

    Implement this function in a competition solution.  It must use only the
    supplied frame and must not read simulator state or target poses.
    """

    del frame
    raise RecognitionNotImplementedError(
        "Recognition algorithm is not included. "
        "Implement puzzle_controller.vision.analyse_frame(frame)."
    )


def save_detection_debug(
    result: VisionResult,
    destination: str | Path,
) -> None:
    """Save a basic input-frame copy.

    Competitors may replace this with an annotated visualisation.  Keeping the
    function allows the public runner to remain unchanged.
    """

    destination_path = Path(destination)
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(
        np.asarray(result.image_rgb, dtype=np.uint8),
        mode="RGB",
    ).save(destination_path, format="PNG")

