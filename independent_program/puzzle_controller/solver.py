"""Puzzle-solver interface for competitors.

The open-source simulator intentionally omits shape matching, edge pairing,
search, scoring and layout-selection logic.  Implement ``solve_puzzle`` while
preserving these public result contracts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .geometry import Point, Polygon, RigidTransform, apply_transform
from .vision import PieceObservation, VisionResult


class SolveNotImplementedError(NotImplementedError):
    """Raised until a competitor supplies a puzzle-solving algorithm."""


@dataclass(frozen=True)
class Placement:
    """Target rigid transform for one observed piece."""

    piece_id: int
    transform: RigidTransform


@dataclass
class AssemblySolution:
    """Complete assembly returned to the public motion runner."""

    placements: dict[int, Placement]
    polygons_mm: dict[int, Polygon]
    width_mm: float
    height_mm: float
    coverage: float
    overlap_mm2: float
    edge_residual_mm: float
    pattern_score: float
    nodes_visited: int

    def target_centroid(self, piece: PieceObservation) -> Point:
        return apply_transform(
            piece.centroid_mm,
            self.placements[piece.piece_id].transform,
        )


@dataclass(frozen=True)
class SolverConfig:
    """Extension point for user-defined solver configuration."""

    options: dict[str, Any] = field(default_factory=dict)


def solve_puzzle(
    vision: VisionResult,
    config: SolverConfig = SolverConfig(),
) -> AssemblySolution:
    """Build a valid rectangular assembly from recognised pieces."""

    del vision, config
    raise SolveNotImplementedError(
        "Puzzle-solving algorithm is not included. "
        "Implement puzzle_controller.solver.solve_puzzle(vision, config)."
    )

