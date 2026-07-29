"""Public geometry contracts for the independent-program scaffold.

Only coordinate types and rigid-transform primitives are included.  Puzzle
matching, polygon search and layout-selection logic are intentionally omitted
from the open-source simulator.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence


Point = tuple[float, float]
Polygon = list[Point]


@dataclass(frozen=True)
class RigidTransform:
    """A rotation followed by a translation in A4 millimetre coordinates."""

    angle_deg: float
    tx: float
    ty: float


def rotate(point: Point, angle_deg: float) -> Point:
    """Rotate one point around the origin."""

    angle = math.radians(angle_deg)
    cosine = math.cos(angle)
    sine = math.sin(angle)
    return (
        point[0] * cosine - point[1] * sine,
        point[0] * sine + point[1] * cosine,
    )


def apply_transform(point: Point, transform: RigidTransform) -> Point:
    """Apply a public solution transform to one point."""

    rotated = rotate(point, transform.angle_deg)
    return rotated[0] + transform.tx, rotated[1] + transform.ty


def transform_polygon(
    polygon: Sequence[Point],
    transform: RigidTransform,
) -> Polygon:
    """Apply a public solution transform to a polygon."""

    return [apply_transform(point, transform) for point in polygon]

