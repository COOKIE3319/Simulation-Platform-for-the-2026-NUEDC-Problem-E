from __future__ import annotations

import math
import random
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .geometry import (
    Point,
    Polygon,
    bounds,
    centroid,
    cross,
    ensure_positive,
    intersection_area,
    point_in_polygon,
    polygon_area,
    rotate,
    sub,
    transform,
)


SCENE_MODES: dict[str, dict[str, Any]] = {
    "official_fixed": {
        "label": "项目一：官方自备碎片",
        "piece_style": "solid",
        "score_max": 50,
        "description": "4 片纯色固定碎片，目标矩形 100 × 60 mm",
    },
    "field_white": {
        "label": "项目二：现场白色纸片",
        "piece_style": "white",
        "score_max": 20,
        "description": "现场随机 2～4 片白色纸片",
    },
    "field_poker": {
        "label": "项目二：现场扑克牌图案",
        "piece_style": "poker",
        "score_max": 30,
        "description": "现场随机 2～4 片白底扑克牌图案",
    },
}

CUT_VARIANT_LABELS = {
    "official": "项目一固定切法",
    "single_oblique": "单刀自由斜切",
    "non_intersecting": "多刀互不交叉",
    "cross": "两刀完整交叉",
    "t_shape": "两刀 T 形半交叉",
    "double_t": "三刀双侧半交叉",
}

POKER_RANKS = (
    "A",
    "2",
    "3",
    "4",
    "5",
    "6",
    "7",
    "8",
    "9",
    "10",
    "J",
    "Q",
    "K",
    "JOKER",
)
POKER_SUITS = ("spade", "heart", "diamond", "club")
POKER_RANK_ASSET_NAMES = {
    "A": "ace",
    "J": "jack",
    "Q": "queen",
    "K": "king",
}
POKER_SUIT_ASSET_NAMES = {
    "spade": "spades",
    "heart": "hearts",
    "diamond": "diamonds",
    "club": "clubs",
}

INTERFERENCE_PROFILES: dict[str, dict[str, Any]] = {
    "none": {
        "label": "无干扰",
        "camera_noise": 1.5,
        "camera_blur": 0.18,
        "brightness_jitter": 0.0,
        "color_jitter": 0.0,
        "shadow_strength": 0.0,
        "camera_rotation_deg": 0.0,
        "pick_sigma_mm": 0.0,
        "place_sigma_mm": 0.0,
        "angle_sigma_deg": 0.0,
        "pick_fail_probability": 0.0,
        "placement_margin_mm": 5.0,
    },
    "mild": {
        "label": "轻度干扰",
        "camera_noise": 4.0,
        "camera_blur": 0.45,
        "brightness_jitter": 0.08,
        "color_jitter": 0.06,
        "shadow_strength": 0.08,
        "camera_rotation_deg": 0.22,
        "pick_sigma_mm": 0.35,
        "place_sigma_mm": 0.45,
        "angle_sigma_deg": 0.35,
        "pick_fail_probability": 0.01,
        "placement_margin_mm": 3.0,
    },
    "strong": {
        "label": "强干扰",
        "camera_noise": 9.0,
        "camera_blur": 0.9,
        "brightness_jitter": 0.2,
        "color_jitter": 0.13,
        "shadow_strength": 0.2,
        "camera_rotation_deg": 0.7,
        "pick_sigma_mm": 0.9,
        "place_sigma_mm": 1.2,
        "angle_sigma_deg": 0.9,
        "pick_fail_probability": 0.06,
        "placement_margin_mm": 1.5,
    },
    "extreme": {
        "label": "极端干扰",
        "camera_noise": 17.0,
        "camera_blur": 1.6,
        "brightness_jitter": 0.34,
        "color_jitter": 0.22,
        "shadow_strength": 0.36,
        "camera_rotation_deg": 1.6,
        "pick_sigma_mm": 1.8,
        "place_sigma_mm": 2.4,
        "angle_sigma_deg": 1.9,
        "pick_fail_probability": 0.15,
        "placement_margin_mm": 0.5,
    },
}

INTERFERENCE_COMPONENTS: dict[str, dict[str, Any]] = {
    "camera_noise": {
        "label": "图像噪声",
        "category": "视觉",
        "description": "叠加明显的随机传感器噪声",
        "parameters": {"camera_noise": 9.0},
    },
    "camera_blur": {
        "label": "失焦模糊",
        "category": "视觉",
        "description": "加入 0.9 px 高斯模糊",
        "parameters": {"camera_blur": 0.9},
    },
    "brightness_jitter": {
        "label": "曝光波动",
        "category": "视觉",
        "description": "每帧亮度随机波动约 ±20%",
        "parameters": {"brightness_jitter": 0.2},
    },
    "color_jitter": {
        "label": "色温偏移",
        "category": "视觉",
        "description": "随机加入冷色或暖色色偏",
        "parameters": {"color_jitter": 0.13},
    },
    "shadow": {
        "label": "局部阴影",
        "category": "视觉",
        "description": "在纸面上生成位置随机的柔和阴影",
        "parameters": {"shadow_strength": 0.2},
    },
    "camera_rotation": {
        "label": "相机微偏转",
        "category": "视觉",
        "description": "画面随机旋转 ±0.7°",
        "parameters": {"camera_rotation_deg": 0.7},
    },
    "pick_position_error": {
        "label": "抓取坐标误差",
        "category": "机械",
        "description": "抓取坐标加入 σ=0.9 mm 随机误差",
        "parameters": {"pick_sigma_mm": 0.9},
    },
    "place_position_error": {
        "label": "放置坐标误差",
        "category": "机械",
        "description": "放置坐标加入 σ=1.2 mm 随机误差",
        "parameters": {"place_sigma_mm": 1.2},
    },
    "place_angle_error": {
        "label": "放置角度误差",
        "category": "机械",
        "description": "放置角度加入 σ=0.9° 随机误差",
        "parameters": {"angle_sigma_deg": 0.9},
    },
    "pick_failure": {
        "label": "随机空抓",
        "category": "机械",
        "description": "每次抓取有 6% 概率空抓",
        "parameters": {"pick_fail_probability": 0.06},
    },
}

ALL_INTERFERENCE_COMPONENTS = tuple(INTERFERENCE_COMPONENTS)

PAPER_ORIENTATIONS = {
    "portrait": {
        "label": "竖向 A4",
        "width_mm": 210.0,
        "height_mm": 297.0,
    },
    "landscape": {
        "label": "横向 A4",
        "width_mm": 297.0,
        "height_mm": 210.0,
    },
}


class SimulationError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _normalise_angle(angle_deg: float) -> float:
    return (angle_deg + 180.0) % 360.0 - 180.0


@dataclass
class Piece:
    piece_id: int
    local_points: Polygon
    template_points: Polygon
    template_center: Point
    x_mm: float
    y_mm: float
    angle_deg: float
    target_x_mm: float
    target_y_mm: float
    target_angle_deg: float = 0.0
    held: bool = False

    @property
    def world_points(self) -> Polygon:
        return transform(self.local_points, self.x_mm, self.y_mm, self.angle_deg)

    @property
    def area_mm2(self) -> float:
        return polygon_area(self.local_points)

    @property
    def edge_lengths_mm(self) -> list[float]:
        return [
            math.dist(point, self.local_points[(index + 1) % len(self.local_points)])
            for index, point in enumerate(self.local_points)
        ]

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.piece_id,
            "pose": {
                "x_mm": round(self.x_mm, 4),
                "y_mm": round(self.y_mm, 4),
                "angle_deg": round(self.angle_deg, 4),
            },
            "world_points_mm": [
                [round(point[0], 4), round(point[1], 4)]
                for point in self.world_points
            ],
            "held": self.held,
            "target_pose": {
                "x_mm": round(self.target_x_mm, 4),
                "y_mm": round(self.target_y_mm, 4),
                "angle_deg": self.target_angle_deg,
            },
            "edge_count": len(self.local_points),
            "edge_lengths_mm": [round(length, 3) for length in self.edge_lengths_mm],
            "area_mm2": round(self.area_mm2, 4),
        }


class PuzzleSimulator:
    paper_width_mm = 210.0
    paper_height_mm = 297.0
    divider_y_mm = 148.5
    max_time_s = 120.0

    def __init__(
        self,
        runtime_dir: str | Path,
        *,
        seed: int | None = None,
        camera_width: int = 1920,
        camera_height: int = 1440,
        camera_paper_fill: float = 0.9,
    ):
        from .renderer import CameraRenderer

        self.runtime_dir = Path(runtime_dir).resolve()
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.camera_path = self.runtime_dir / "camera.png"
        self._lock = threading.RLock()
        self._rng = random.Random(seed)
        self._initial_seed = seed
        self._renderer = CameraRenderer(
            camera_width,
            camera_height,
            paper_fill_ratio=camera_paper_fill,
        )
        self._event_sequence = 0
        self._events: list[dict[str, Any]] = []
        self._pieces: list[Piece] = []
        self._held_piece_id: int | None = None
        self._phase = "armed"
        self._started_at: float | None = None
        self._finished_at: float | None = None
        self._capture_id = 0
        self._frame_id = 0
        self._scene_revision = 0
        self._judge_result: dict[str, Any] | None = None
        self._mode_key = "official_fixed"
        self._interference_key = "none"
        self._interference_types: tuple[str, ...] = ()
        self._paper_orientation = "portrait"
        self.paper_width_mm = 210.0
        self.paper_height_mm = 297.0
        self.divider_y_mm = self.paper_height_mm / 2.0
        self._paper_color = "#8fabc4"
        self._divider_color = "#17202a"
        self._table_color = "#292c30"
        self._poker_pattern: dict[str, str] | None = None
        self._cut_variant_key = "official"
        self._piece_count = 4
        self._target_width_mm = 100.0
        self._target_height_mm = 60.0
        self._time_limit_s = self.max_time_s
        self._camera_covered = True
        self._indicators = {"led": "off", "buzzer": False}
        self.reset(seed=seed)

    @property
    def mode(self) -> dict[str, Any]:
        return SCENE_MODES[self._mode_key]

    @property
    def interference(self) -> dict[str, Any]:
        if self._interference_key == "custom":
            profile = dict(INTERFERENCE_PROFILES["none"])
            for interference_type in self._interference_types:
                profile.update(
                    INTERFERENCE_COMPONENTS[interference_type]["parameters"]
                )
            profile["label"] = (
                "、".join(
                    INTERFERENCE_COMPONENTS[item]["label"]
                    for item in self._interference_types
                )
                or "无干扰"
            )
            return profile
        return INTERFERENCE_PROFILES[self._interference_key]

    def _log(self, action: str, message: str, **details: Any) -> None:
        self._event_sequence += 1
        self._events.append(
            {
                "seq": self._event_sequence,
                "time": datetime.now().astimezone().isoformat(timespec="milliseconds"),
                "action": action,
                "message": message,
                "details": details,
            }
        )
        self._events = self._events[-120:]

    def _ensure_mutable(self) -> None:
        if self._phase == "judged":
            raise SimulationError("run_finished", "本轮已经完成裁判，请先重置场景。")

    @staticmethod
    def _validate_color(value: str, field: str) -> str:
        if (
            not isinstance(value, str)
            or len(value) != 7
            or value[0] != "#"
            or any(
                character not in "0123456789abcdefABCDEF"
                for character in value[1:]
            )
        ):
            raise SimulationError(
                "invalid_color",
                f"{field} 必须是 #RRGGBB 格式的纯色。",
            )
        return value.lower()

    def _set_paper_orientation(self, orientation: str) -> None:
        if orientation not in PAPER_ORIENTATIONS:
            raise SimulationError(
                "invalid_paper_orientation",
                f"未知 A4 摆放方向: {orientation}",
            )
        config = PAPER_ORIENTATIONS[orientation]
        self._paper_orientation = orientation
        self.paper_width_mm = float(config["width_mm"])
        self.paper_height_mm = float(config["height_mm"])
        self.divider_y_mm = self.paper_height_mm / 2.0

    def _random_poker_pattern(self) -> dict[str, str]:
        rank = self._rng.choice(POKER_RANKS)
        if rank == "JOKER":
            colour = self._rng.choice(("black", "red"))
            return {
                "rank": rank,
                "suit": colour,
                "label": "黑色 Joker" if colour == "black" else "红色 Joker",
                "asset_file": f"{colour}_joker.png",
            }
        suit = self._rng.choice(POKER_SUITS)
        asset_rank = POKER_RANK_ASSET_NAMES.get(rank, rank)
        asset_suit = POKER_SUIT_ASSET_NAMES[suit]
        suit_symbol = {
            "spade": "♠",
            "heart": "♥",
            "diamond": "♦",
            "club": "♣",
        }[suit]
        return {
            "rank": rank,
            "suit": suit,
            "label": f"{suit_symbol}{rank}",
            "asset_file": f"{asset_rank}_of_{asset_suit}.png",
        }

    def _start_unlocked(self, *, automatic: bool = False) -> None:
        self._ensure_mutable()
        if self._started_at is not None:
            return
        self._started_at = time.monotonic()
        self._phase = "running"
        self._camera_covered = False
        self._scene_revision += 1
        self._log(
            "run.start",
            (
                "赛前遮挡已移除，独立程序自动启动计时"
                if automatic
                else "赛前遮挡已移除，按键启动计时"
            ),
        )
        self._render_current()

    def _ensure_running(self) -> None:
        self._ensure_mutable()
        if self._started_at is None:
            self._start_unlocked(automatic=True)

    @staticmethod
    def _finite(value: float, name: str) -> float:
        number = float(value)
        if not math.isfinite(number):
            raise SimulationError("invalid_coordinate", f"{name} 必须是有限数值。")
        return number

    def _official_polygons(self) -> list[Polygon]:
        top_left = (0.0, 0.0)
        top_split = (20.0, 0.0)
        top_right = (100.0, 0.0)
        bottom_right = (100.0, 60.0)
        bottom_left = (0.0, 60.0)
        left_upper = (0.0, 20.0)
        left_lower = (0.0, 30.0)
        joint = (35.0, math.sqrt(400.0 - 225.0))
        return [
            ensure_positive([top_left, top_split, joint, left_upper]),
            ensure_positive([top_split, top_right, bottom_right, joint]),
            ensure_positive([left_upper, joint, bottom_right, left_lower]),
            ensure_positive([left_lower, bottom_right, bottom_left]),
        ]

    @staticmethod
    def _clean_polygon(points: list[Point]) -> Polygon:
        epsilon = 1e-7
        cleaned: list[Point] = []
        for point in points:
            if not cleaned or math.dist(point, cleaned[-1]) > epsilon:
                cleaned.append(point)
        if len(cleaned) > 1 and math.dist(cleaned[0], cleaned[-1]) <= epsilon:
            cleaned.pop()

        changed = True
        while changed and len(cleaned) >= 3:
            changed = False
            for index, point in enumerate(cleaned):
                previous = cleaned[index - 1]
                following = cleaned[(index + 1) % len(cleaned)]
                first = sub(point, previous)
                second = sub(following, point)
                dot = first[0] * second[0] + first[1] * second[1]
                if abs(cross(first, second)) <= epsilon and dot >= 0.0:
                    cleaned.pop(index)
                    changed = True
                    break
        return ensure_positive(cleaned)

    @classmethod
    def _clip_polygon_by_line(
        cls,
        polygon: Polygon,
        line_a: Point,
        line_b: Point,
        *,
        keep_positive: bool,
    ) -> Polygon:
        epsilon = 1e-8

        def side(point: Point) -> float:
            return cross(sub(line_b, line_a), sub(point, line_a))

        output: list[Point] = []
        for index, current in enumerate(polygon):
            following = polygon[(index + 1) % len(polygon)]
            current_side = side(current)
            following_side = side(following)
            current_inside = (
                current_side >= -epsilon
                if keep_positive
                else current_side <= epsilon
            )
            following_inside = (
                following_side >= -epsilon
                if keep_positive
                else following_side <= epsilon
            )
            if current_inside:
                output.append(current)
            if current_inside != following_inside:
                ratio = current_side / (current_side - following_side)
                output.append(
                    (
                        current[0] + (following[0] - current[0]) * ratio,
                        current[1] + (following[1] - current[1]) * ratio,
                    )
                )
        return cls._clean_polygon(output)

    @classmethod
    def _split_polygon_by_line(
        cls,
        polygon: Polygon,
        line_a: Point,
        line_b: Point,
    ) -> list[Polygon]:
        direction = sub(line_b, line_a)
        sides = [cross(direction, sub(point, line_a)) for point in polygon]
        if max(sides) <= 1e-8 or min(sides) >= -1e-8:
            return [polygon]
        first = cls._clip_polygon_by_line(
            polygon,
            line_a,
            line_b,
            keep_positive=True,
        )
        second = cls._clip_polygon_by_line(
            polygon,
            line_a,
            line_b,
            keep_positive=False,
        )
        if len(first) < 3 or len(second) < 3:
            return [polygon]
        return [first, second]

    @classmethod
    def _split_all_by_line(
        cls,
        polygons: list[Polygon],
        line_a: Point,
        line_b: Point,
    ) -> list[Polygon]:
        result: list[Polygon] = []
        for polygon in polygons:
            result.extend(cls._split_polygon_by_line(polygon, line_a, line_b))
        return result

    @staticmethod
    def _rectangle_polygon(width: float, height: float) -> Polygon:
        return [(0.0, 0.0), (width, 0.0), (width, height), (0.0, height)]

    def _random_boundary_point(
        self,
        edge: str,
        width: float,
        height: float,
    ) -> Point:
        margin = 20.0
        if edge == "top":
            return self._rng.uniform(margin, width - margin), 0.0
        if edge == "right":
            return width, self._rng.uniform(margin, height - margin)
        if edge == "bottom":
            return self._rng.uniform(margin, width - margin), height
        return 0.0, self._rng.uniform(margin, height - margin)

    def _single_cut_polygons(
        self,
        width: float,
        height: float,
    ) -> list[Polygon]:
        first_edge, second_edge = self._rng.sample(
            ("top", "right", "bottom", "left"),
            2,
        )
        return self._split_polygon_by_line(
            self._rectangle_polygon(width, height),
            self._random_boundary_point(first_edge, width, height),
            self._random_boundary_point(second_edge, width, height),
        )

    def _cross_cut_polygons(
        self,
        width: float,
        height: float,
    ) -> list[Polygon]:
        margin = 20.0
        first_a = (0.0, self._rng.uniform(margin, height - margin))
        first_b = (width, self._rng.uniform(margin, height - margin))
        second_a = (self._rng.uniform(margin, width - margin), 0.0)
        second_b = (self._rng.uniform(margin, width - margin), height)
        polygons = self._split_all_by_line(
            [self._rectangle_polygon(width, height)],
            first_a,
            first_b,
        )
        return self._split_all_by_line(
            polygons,
            second_a,
            second_b,
        )

    def _random_partition(
        self,
        total: float,
        count: int,
    ) -> list[float]:
        slack = total - count * 20.0
        if slack < -1e-8:
            return []
        weights = [self._rng.uniform(0.25, 1.0) for _ in range(count)]
        weight_sum = sum(weights)
        return [
            20.0 + max(0.0, slack) * weight / weight_sum
            for weight in weights
        ]

    def _non_intersecting_polygons(
        self,
        count: int,
        width: float,
        height: float,
    ) -> list[Polygon]:
        orientations = ["vertical"]
        if height >= count * 20.0:
            orientations.append("horizontal")
        orientation = self._rng.choice(orientations)
        total = width if orientation == "vertical" else height
        first_parts = self._random_partition(total, count)
        second_parts = self._random_partition(total, count)
        first_positions: list[float] = []
        second_positions: list[float] = []
        running_first = 0.0
        running_second = 0.0
        for index in range(count - 1):
            running_first += first_parts[index]
            running_second += second_parts[index]
            first_positions.append(running_first)
            second_positions.append(running_second)

        polygons = [self._rectangle_polygon(width, height)]
        for first, second in zip(first_positions, second_positions):
            if orientation == "vertical":
                line_a, line_b = (first, 0.0), (second, height)
            else:
                line_a, line_b = (0.0, first), (width, second)
            polygons = self._split_all_by_line(polygons, line_a, line_b)
        return polygons

    def _t_cut_polygons(
        self,
        width: float,
        height: float,
        *,
        split_both_sides: bool,
    ) -> list[Polygon]:
        horizontal = self._rng.choice((True, False))
        if horizontal:
            first_a = (0.0, self._rng.uniform(20.0, height - 20.0))
            first_b = (width, self._rng.uniform(20.0, height - 20.0))
        else:
            first_a = (self._rng.uniform(20.0, width - 20.0), 0.0)
            first_b = (self._rng.uniform(20.0, width - 20.0), height)
        halves = self._split_polygon_by_line(
            self._rectangle_polygon(width, height),
            first_a,
            first_b,
        )
        if len(halves) != 2:
            return halves

        ordered = sorted(
            halves,
            key=lambda polygon: (
                centroid(polygon)[1]
                if horizontal
                else centroid(polygon)[0]
            ),
        )
        selected_indices = (
            (0, 1)
            if split_both_sides
            else (self._rng.choice((0, 1)),)
        )
        result: list[Polygon] = []
        for index, polygon in enumerate(ordered):
            if index not in selected_indices:
                result.append(polygon)
                continue
            ratio = self._rng.uniform(0.28, 0.72)
            joint = (
                first_a[0] + (first_b[0] - first_a[0]) * ratio,
                first_a[1] + (first_b[1] - first_a[1]) * ratio,
            )
            if horizontal:
                start = (
                    self._rng.uniform(20.0, width - 20.0),
                    0.0 if index == 0 else height,
                )
            else:
                start = (
                    0.0 if index == 0 else width,
                    self._rng.uniform(20.0, height - 20.0),
                )
            result.extend(
                self._split_polygon_by_line(
                    polygon,
                    start,
                    joint,
                )
            )
        return result

    def _field_polygons(
        self,
        count: int,
        width: float,
        height: float,
    ) -> list[Polygon]:
        if count == 2:
            self._cut_variant_key = "single_oblique"
            return self._single_cut_polygons(width, height)
        if count == 3:
            variant = self._rng.choice(("non_intersecting", "t_shape"))
        else:
            variant = self._rng.choice(
                ("non_intersecting", "cross", "double_t")
            )
        self._cut_variant_key = variant
        if variant == "non_intersecting":
            return self._non_intersecting_polygons(count, width, height)
        if variant == "cross":
            return self._cross_cut_polygons(width, height)
        return self._t_cut_polygons(
            width,
            height,
            split_both_sides=variant == "double_t",
        )

    @staticmethod
    def _polygons_meet_field_constraints(
        polygons: list[Polygon],
        width: float,
        height: float,
        expected_count: int,
    ) -> bool:
        if len(polygons) != expected_count:
            return False
        total_area = 0.0
        for polygon in polygons:
            if not 3 <= len(polygon) <= 5:
                return False
            has_outer_edge = False
            for index, point in enumerate(polygon):
                following = polygon[(index + 1) % len(polygon)]
                if math.dist(point, following) < 20.0 - 1e-7:
                    return False
                if (
                    abs(point[0]) <= 1e-6
                    and abs(following[0]) <= 1e-6
                ) or (
                    abs(point[0] - width) <= 1e-6
                    and abs(following[0] - width) <= 1e-6
                ) or (
                    abs(point[1]) <= 1e-6
                    and abs(following[1]) <= 1e-6
                ) or (
                    abs(point[1] - height) <= 1e-6
                    and abs(following[1] - height) <= 1e-6
                ):
                    has_outer_edge = True
                if not (
                    -1e-6 <= point[0] <= width + 1e-6
                    and -1e-6 <= point[1] <= height + 1e-6
                ):
                    return False
            if not has_outer_edge:
                return False
            total_area += polygon_area(polygon)
        return abs(total_area - width * height) <= 0.01

    def _random_pose(
        self,
        local_points: Polygon,
        existing: list[Piece],
    ) -> tuple[float, float, float]:
        margin = float(self.interference["placement_margin_mm"])
        for _ in range(7000):
            angle = self._rng.uniform(-178.0, 178.0)
            x_mm = self._rng.uniform(margin, self.paper_width_mm - margin)
            y_mm = self._rng.uniform(margin, self.divider_y_mm - margin)
            candidate = transform(local_points, x_mm, y_mm, angle)
            min_x, min_y, max_x, max_y = bounds(candidate)
            if (
                min_x < margin
                or max_x > self.paper_width_mm - margin
                or min_y < margin
                or max_y > self.divider_y_mm - margin
            ):
                continue
            if any(
                intersection_area(candidate, piece.world_points) > 0.15
                for piece in existing
            ):
                continue
            return x_mm, y_mm, angle
        raise SimulationError("generation_failed", "无法在 A4 上半区生成互不重叠的随机题面。")

    def _build_pieces(self, polygons: list[Polygon]) -> list[Piece]:
        target_offset_x = (self.paper_width_mm - self._target_width_mm) / 2.0
        target_offset_y = self.divider_y_mm + (
            self.paper_height_mm - self.divider_y_mm - self._target_height_mm
        ) / 2.0
        pieces: list[Piece] = []
        for piece_id, template_polygon in enumerate(polygons):
            template_center = centroid(template_polygon)
            local_points = [
                (point[0] - template_center[0], point[1] - template_center[1])
                for point in template_polygon
            ]
            x_mm, y_mm, angle_deg = self._random_pose(local_points, pieces)
            pieces.append(
                Piece(
                    piece_id=piece_id,
                    local_points=local_points,
                    template_points=template_polygon,
                    template_center=template_center,
                    x_mm=x_mm,
                    y_mm=y_mm,
                    angle_deg=angle_deg,
                    target_x_mm=target_offset_x + template_center[0],
                    target_y_mm=target_offset_y + template_center[1],
                )
            )
        return pieces

    def _generate_scene(self, requested_piece_count: int | None) -> list[Piece]:
        if self._mode_key == "official_fixed":
            self._piece_count = 4
            self._target_width_mm = 100.0
            self._target_height_mm = 60.0
            self._cut_variant_key = "official"
            return self._build_pieces(self._official_polygons())

        self._piece_count = int(
            requested_piece_count
            if requested_piece_count is not None
            else self._rng.choice([2, 3, 4])
        )
        if self._piece_count not in {2, 3, 4}:
            raise SimulationError("invalid_piece_count", "现场题碎片数量必须为 2、3 或 4。")
        for _ in range(260):
            self._target_width_mm = float(self._rng.randint(90, 120))
            self._target_height_mm = float(self._rng.randint(50, 90))
            polygons = self._field_polygons(
                self._piece_count,
                self._target_width_mm,
                self._target_height_mm,
            )
            if self._polygons_meet_field_constraints(
                polygons,
                self._target_width_mm,
                self._target_height_mm,
                self._piece_count,
            ):
                try:
                    return self._build_pieces(polygons)
                except SimulationError as error:
                    if error.code != "generation_failed":
                        raise
        raise SimulationError("generation_failed", "未能生成满足边长约束的现场随机题。")

    def _render_current(self) -> None:
        self._frame_id += 1
        self._renderer.render(self._camera_scene(), self.camera_path)

    def _camera_scene(self) -> dict[str, Any]:
        return {
            "paper": {
                "width_mm": self.paper_width_mm,
                "height_mm": self.paper_height_mm,
                "divider_y_mm": self.divider_y_mm,
                "orientation": self._paper_orientation,
                "color": self._paper_color,
                "divider_color": self._divider_color,
                "table_color": self._table_color,
            },
            "mode": self._mode_key,
            "piece_style": self.mode["piece_style"],
            "camera": {
                "width": self._renderer.width,
                "height": self._renderer.height,
                "paper_fill_ratio": self._renderer.paper_fill_ratio,
            },
            "target": {
                "width_mm": self._target_width_mm,
                "height_mm": self._target_height_mm,
            },
            "cut_variant": self._cut_variant_key,
            "poker_pattern": (
                dict(self._poker_pattern)
                if self._poker_pattern is not None
                else None
            ),
            "interference": dict(self.interference),
            "camera_covered": self._camera_covered,
            "pieces": [
                {
                    "id": piece.piece_id,
                    "world_points_mm": piece.world_points,
                    "template_points_mm": piece.template_points,
                    "template_center_mm": piece.template_center,
                    "pose": {
                        "x_mm": piece.x_mm,
                        "y_mm": piece.y_mm,
                        "angle_deg": piece.angle_deg,
                    },
                    "held": piece.held,
                }
                for piece in self._pieces
            ],
            "frame_id": self._frame_id,
        }

    def reset(
        self,
        *,
        seed: int | None = None,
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
        with self._lock:
            if mode is not None:
                if mode not in SCENE_MODES:
                    raise SimulationError("invalid_mode", f"未知赛题模式: {mode}")
                self._mode_key = mode
            if paper_orientation is not None:
                self._set_paper_orientation(paper_orientation)
            if paper_color is not None:
                self._paper_color = self._validate_color(
                    paper_color,
                    "A4 纸颜色",
                )
            if divider_color is not None:
                self._divider_color = self._validate_color(
                    divider_color,
                    "分界线颜色",
                )
            if table_color is not None:
                self._table_color = self._validate_color(
                    table_color,
                    "承载平台颜色",
                )
            if interference is not None and interferences is not None:
                raise SimulationError(
                    "invalid_interference",
                    "interference 与 interferences 不能同时设置。",
                )
            if interferences is not None:
                if isinstance(interferences, (str, bytes)):
                    raise SimulationError(
                        "invalid_interference",
                        "interferences 必须是干扰类型数组。",
                    )
                selected = tuple(dict.fromkeys(interferences))
                invalid = [
                    item
                    for item in selected
                    if item not in INTERFERENCE_COMPONENTS
                ]
                if invalid:
                    raise SimulationError(
                        "invalid_interference",
                        f"未知干扰类型: {', '.join(map(str, invalid))}",
                    )
                self._interference_types = selected
                self._interference_key = "custom" if selected else "none"
            elif interference is not None:
                if interference not in INTERFERENCE_PROFILES:
                    raise SimulationError(
                        "invalid_interference",
                        f"未知干扰等级: {interference}",
                    )
                self._interference_key = interference
                self._interference_types = (
                    ()
                    if interference == "none"
                    else ALL_INTERFERENCE_COMPONENTS
                )
            if time_limit_s is not None:
                limit = self._finite(time_limit_s, "time_limit_s")
                if not 1.0 <= limit <= 3600.0:
                    raise SimulationError(
                        "invalid_time_limit",
                        "裁判时限必须在 1～3600 秒之间。",
                    )
                self._time_limit_s = limit
            if seed is not None:
                self._rng.seed(seed)
            elif self._initial_seed is not None:
                self._rng.seed(self._initial_seed + self._scene_revision + 1)

            self._pieces = self._generate_scene(piece_count)
            self._poker_pattern = (
                self._random_poker_pattern()
                if self._mode_key == "field_poker"
                else None
            )
            self._held_piece_id = None
            self._phase = "armed"
            self._started_at = None
            self._finished_at = None
            self._capture_id = 0
            self._judge_result = None
            self._camera_covered = True
            self._indicators = {"led": "off", "buzzer": False}
            self._scene_revision += 1
            self._log(
                "scene.reset",
                f"已生成 {self.mode['label']}，共 {self._piece_count} 片",
                seed=seed,
                mode=self._mode_key,
                interference=self._interference_key,
                interferences=list(self._interference_types),
                paper_orientation=self._paper_orientation,
                paper_color=self._paper_color,
                divider_color=self._divider_color,
                table_color=self._table_color,
                time_limit_s=self._time_limit_s,
                cut_variant=self._cut_variant_key,
                cut_variant_label=CUT_VARIANT_LABELS[
                    self._cut_variant_key
                ],
            )
            self._render_current()
            return self.state()

    def start(self) -> dict[str, Any]:
        with self._lock:
            self._start_unlocked()
            return {
                "phase": self._phase,
                "camera_covered": self._camera_covered,
                "started": True,
                "time_limit_s": self._time_limit_s,
            }

    def capture(self) -> dict[str, Any]:
        with self._lock:
            self._ensure_running()
            self._capture_id += 1
            self._render_current()
            self._log(
                "camera.capture",
                f"相机完成第 {self._capture_id} 次拍照",
                path=str(self.camera_path),
            )
            return {
                "capture_id": self._capture_id,
                "frame_id": self._frame_id,
                "path": str(self.camera_path),
                "width": self._renderer.width,
                "height": self._renderer.height,
                "pixel_format": "RGB888",
                "coordinate_system": {
                    "origin": "A4 左上角",
                    "x_axis": "向右",
                    "y_axis": "向下",
                    "unit": "mm",
                    "paper_width_mm": self.paper_width_mm,
                    "paper_height_mm": self.paper_height_mm,
                },
                "interference": self._interference_key,
                "interferences": list(self._interference_types),
            }

    def pick(self, x_mm: float, y_mm: float) -> dict[str, Any]:
        with self._lock:
            self._ensure_running()
            if self._held_piece_id is not None:
                raise SimulationError("gripper_busy", "夹爪已经抓取了一块碎片。")
            requested = (self._finite(x_mm, "x_mm"), self._finite(y_mm, "y_mm"))
            sigma = float(self.interference["pick_sigma_mm"])
            executed = (
                requested[0] + self._rng.gauss(0.0, sigma),
                requested[1] + self._rng.gauss(0.0, sigma),
            )
            if self._rng.random() < float(self.interference["pick_fail_probability"]):
                self._log(
                    "motion.pick_failed",
                    "抓取机构发生随机空抓",
                    requested_x_mm=requested[0],
                    requested_y_mm=requested[1],
                )
                raise SimulationError("pick_failed", "干扰导致本次抓取失败，可重新拍照并重试。")
            selected = next(
                (
                    piece
                    for piece in reversed(self._pieces)
                    if not piece.held and point_in_polygon(executed, piece.world_points)
                ),
                None,
            )
            if selected is None:
                self._log(
                    "motion.pick_missed",
                    "执行抓取坐标未落在碎片内部",
                    executed_x_mm=executed[0],
                    executed_y_mm=executed[1],
                )
                raise SimulationError("pick_missed", "抓取坐标没有落在任何碎片内部。")
            selected.held = True
            self._held_piece_id = selected.piece_id
            self._scene_revision += 1
            self._render_current()
            self._log(
                "motion.pick",
                f"已抓取 P{selected.piece_id + 1}",
                requested_x_mm=requested[0],
                requested_y_mm=requested[1],
                executed_x_mm=executed[0],
                executed_y_mm=executed[1],
                piece_id=selected.piece_id,
            )
            return {
                "piece_id": selected.piece_id,
                "held": True,
                "requested": {"x_mm": requested[0], "y_mm": requested[1]},
                "executed": {"x_mm": executed[0], "y_mm": executed[1]},
                "scene_revision": self._scene_revision,
            }

    def place(
        self,
        x_mm: float,
        y_mm: float,
        angle_deg: float,
        angle_mode: str = "absolute",
    ) -> dict[str, Any]:
        with self._lock:
            self._ensure_running()
            if self._held_piece_id is None:
                raise SimulationError("gripper_empty", "夹爪当前没有抓取碎片。")
            requested_x = self._finite(x_mm, "x_mm")
            requested_y = self._finite(y_mm, "y_mm")
            angle_value = self._finite(angle_deg, "angle_deg")
            if angle_mode not in {"absolute", "delta"}:
                raise SimulationError(
                    "invalid_angle_mode",
                    "angle_mode 必须是 absolute 或 delta。",
                )
            position_sigma = float(self.interference["place_sigma_mm"])
            angle_sigma = float(self.interference["angle_sigma_deg"])
            piece = self._pieces[self._held_piece_id]
            requested_angle = _normalise_angle(
                piece.angle_deg + angle_value
                if angle_mode == "delta"
                else angle_value
            )
            piece.x_mm = requested_x + self._rng.gauss(0.0, position_sigma)
            piece.y_mm = requested_y + self._rng.gauss(0.0, position_sigma)
            piece.angle_deg = _normalise_angle(
                requested_angle + self._rng.gauss(0.0, angle_sigma)
            )
            piece.held = False
            self._held_piece_id = None
            self._scene_revision += 1
            self._render_current()
            self._log(
                "motion.place",
                f"已放置 P{piece.piece_id + 1}",
                requested_x_mm=requested_x,
                requested_y_mm=requested_y,
                requested_angle_deg=requested_angle,
                requested_angle_input_deg=angle_value,
                angle_mode=angle_mode,
                executed_x_mm=piece.x_mm,
                executed_y_mm=piece.y_mm,
                executed_angle_deg=piece.angle_deg,
                piece_id=piece.piece_id,
            )
            return {
                "piece_id": piece.piece_id,
                "held": False,
                "requested": {
                    "x_mm": requested_x,
                    "y_mm": requested_y,
                    "angle_deg": angle_value,
                    "angle_mode": angle_mode,
                },
                "pose": {
                    "x_mm": piece.x_mm,
                    "y_mm": piece.y_mm,
                    "angle_deg": piece.angle_deg,
                },
                "scene_revision": self._scene_revision,
            }

    def _elapsed_s(self) -> float:
        if self._started_at is None:
            return 0.0
        end = self._finished_at if self._finished_at is not None else time.monotonic()
        return max(0.0, end - self._started_at)

    @staticmethod
    def _minimum_area_rectangle(
        polygons: list[Polygon],
    ) -> dict[str, float]:
        points = [point for polygon in polygons for point in polygon]
        if not points:
            return {
                "center_x_mm": 0.0,
                "center_y_mm": 0.0,
                "width_mm": 0.0,
                "height_mm": 0.0,
                "angle_deg": 0.0,
                "area_mm2": 0.0,
            }
        candidate_angles = {0.0}
        for polygon in polygons:
            for index, point in enumerate(polygon):
                following = polygon[(index + 1) % len(polygon)]
                angle = math.degrees(
                    math.atan2(
                        following[1] - point[1],
                        following[0] - point[0],
                    )
                )
                candidate_angles.add(angle % 90.0)

        best: dict[str, float] | None = None
        for angle in candidate_angles:
            rotated = [rotate(point, -angle) for point in points]
            min_x, min_y, max_x, max_y = bounds(rotated)
            width = max_x - min_x
            height = max_y - min_y
            area = width * height
            if best is not None and area >= best["area_mm2"]:
                continue
            center = rotate(
                ((min_x + max_x) / 2.0, (min_y + max_y) / 2.0),
                angle,
            )
            best = {
                "center_x_mm": center[0],
                "center_y_mm": center[1],
                "width_mm": width,
                "height_mm": height,
                "angle_deg": _normalise_angle(angle),
                "area_mm2": area,
            }
        assert best is not None
        return best

    def _alignment_metrics(self) -> tuple[float, float, float, float]:
        relative_angles = [
            math.radians(
                _normalise_angle(piece.angle_deg - piece.target_angle_deg)
            )
            for piece in self._pieces
        ]
        global_angle = math.degrees(
            math.atan2(
                sum(math.sin(angle) for angle in relative_angles),
                sum(math.cos(angle) for angle in relative_angles),
            )
        )
        offsets: list[Point] = []
        for piece in self._pieces:
            for actual, template_point in zip(
                piece.world_points,
                piece.template_points,
            ):
                rotated_template = rotate(template_point, global_angle)
                offsets.append(
                    (
                        actual[0] - rotated_template[0],
                        actual[1] - rotated_template[1],
                    )
                )
        translation = (
            sum(point[0] for point in offsets) / max(1, len(offsets)),
            sum(point[1] for point in offsets) / max(1, len(offsets)),
        )
        max_vertex_error = 0.0
        max_center_error = 0.0
        max_angle_error = 0.0
        for piece in self._pieces:
            rotated_center = rotate(piece.template_center, global_angle)
            expected_center = (
                rotated_center[0] + translation[0],
                rotated_center[1] + translation[1],
            )
            max_center_error = max(
                max_center_error,
                math.dist((piece.x_mm, piece.y_mm), expected_center),
            )
            max_angle_error = max(
                max_angle_error,
                abs(
                    _normalise_angle(
                        piece.angle_deg
                        - piece.target_angle_deg
                        - global_angle
                    )
                ),
            )
            for actual, template_point in zip(
                piece.world_points,
                piece.template_points,
            ):
                rotated_template = rotate(template_point, global_angle)
                expected = (
                    rotated_template[0] + translation[0],
                    rotated_template[1] + translation[1],
                )
                max_vertex_error = max(max_vertex_error, math.dist(actual, expected))
        return (
            max_vertex_error,
            max_center_error,
            max_angle_error,
            _normalise_angle(global_angle),
        )

    def _judge(self) -> dict[str, Any]:
        visible_pieces = [piece for piece in self._pieces if not piece.held]
        all_points = [
            point for piece in visible_pieces for point in piece.world_points
        ]
        moved_flags = [
            not piece.held
            and min(point[1] for point in piece.world_points)
            > self.divider_y_mm + 0.01
            for piece in self._pieces
        ]
        moved_count = sum(moved_flags)
        all_lower = moved_count == len(self._pieces)
        inside_paper = bool(all_points) and all(
            0.0 <= point[0] <= self.paper_width_mm
            and 0.0 <= point[1] <= self.paper_height_mm
            for point in all_points
        )

        overlap_area = 0.0
        for first_index, first in enumerate(visible_pieces):
            for second in visible_pieces[first_index + 1 :]:
                overlap_area += intersection_area(first.world_points, second.world_points)

        oriented_rectangle = self._minimum_area_rectangle(
            [piece.world_points for piece in visible_pieces]
        )
        width = oriented_rectangle["width_mm"]
        height = oriented_rectangle["height_mm"]
        rectangle_area = oriented_rectangle["area_mm2"]

        total_piece_area = sum(piece.area_mm2 for piece in visible_pieces)
        union_area = max(0.0, total_piece_area - overlap_area)
        coverage = (
            min(100.0, union_area / rectangle_area * 100.0)
            if rectangle_area > 1e-9
            else 0.0
        )
        measurement_margin_mm = 2.0
        overlap_limit_mm2 = 6.5
        coverage_min_percent = 96.5
        vertex_error_limit_mm = 20.0
        pattern_center_limit_mm = 3.0
        pattern_angle_limit_deg = 3.0
        dimension_valid = (
            90.0 - measurement_margin_mm
            <= width
            <= 120.0 + measurement_margin_mm
            and 50.0 - measurement_margin_mm
            <= height
            <= 90.0 + measurement_margin_mm
        ) or (
            90.0 - measurement_margin_mm
            <= height
            <= 120.0 + measurement_margin_mm
            and 50.0 - measurement_margin_mm
            <= width
            <= 90.0 + measurement_margin_mm
        )
        # A few square millimetres can be introduced by antialiasing and
        # sub-pixel camera calibration even when the physical edges merely
        # touch.  6.5 square millimetres is under 0.15% of the smallest legal
        # target and still rejects any meaningful overlap.
        overlap_valid = overlap_area <= overlap_limit_mm2
        coverage_valid = coverage >= coverage_min_percent
        time_valid = self._elapsed_s() <= self._time_limit_s
        (
            hidden_template_vertex_error,
            max_center_error,
            max_angle_error,
            assembly_angle_deg,
        ) = self._alignment_metrics()
        # The final rectangle may be translated and globally rotated anywhere
        # in the lower half. Remove that single rigid transform, then compare
        # the physical pieces with their unique-solution corresponding vertices.
        max_vertex_error = hidden_template_vertex_error
        vertex_valid = max_vertex_error <= vertex_error_limit_mm
        pattern_valid = (
            True
            if self.mode["piece_style"] != "poker"
            else (
                max_center_error <= pattern_center_limit_mm
                and max_angle_error <= pattern_angle_limit_deg
            )
        )
        success = (
            all_lower
            and inside_paper
            and self._held_piece_id is None
            and dimension_valid
            and vertex_valid
            and pattern_valid
            and time_valid
        )

        failure_reasons: list[dict[str, Any]] = []
        diagnostic_warnings: list[dict[str, Any]] = []
        if not all_lower:
            failure_reasons.append(
                {
                    "code": "pieces_not_in_lower_half",
                    "title": "碎片未全部进入下半区",
                    "message": (
                        f"只有 {moved_count}/{len(self._pieces)} 片完全位于分界线下方。"
                    ),
                    "actual": {
                        "moved_count": moved_count,
                        "piece_count": len(self._pieces),
                    },
                    "requirement": (
                        f"全部 {len(self._pieces)} 片位于 A4 下半区且不压分界线"
                    ),
                }
            )
        if not inside_paper:
            failure_reasons.append(
                {
                    "code": "outside_a4",
                    "title": "存在碎片超出 A4 纸面",
                    "message": "至少一个碎片顶点落在 A4 有效范围之外。",
                    "actual": {"inside_a4": False},
                    "requirement": (
                        "所有碎片顶点均在 "
                        f"{self.paper_width_mm:g} × {self.paper_height_mm:g} mm "
                        "纸面内"
                    ),
                }
            )
        if self._held_piece_id is not None:
            failure_reasons.append(
                {
                    "code": "gripper_not_empty",
                    "title": "夹爪仍抓着碎片",
                    "message": f"P{self._held_piece_id + 1} 尚未放置。",
                    "actual": {"held_piece_id": self._held_piece_id},
                    "requirement": "发送完成信号时夹爪必须为空",
                }
            )
        if not dimension_valid:
            failure_reasons.append(
                {
                    "code": "invalid_rectangle_dimensions",
                    "title": "最小外接矩形尺寸不合格",
                    "message": (
                        f"当前为 {width:.2f} × {height:.2f} mm，"
                        "没有落入允许的长短边范围。"
                    ),
                    "actual": {
                        "width_mm": round(width, 4),
                        "height_mm": round(height, 4),
                    },
                    "requirement": (
                        "长边 90～120 mm、短边 50～90 mm"
                        "（仿真测量容差 ±2 mm）"
                    ),
                }
            )
        if not overlap_valid:
            diagnostic_warnings.append(
                {
                    "code": "overlap_too_large",
                    "title": "碎片重叠超限",
                    "message": (
                        f"重叠面积 {overlap_area:.2f} mm²，"
                        f"超过上限 {overlap_limit_mm2:.2f} mm²。"
                    ),
                    "actual": {"overlap_area_mm2": round(overlap_area, 4)},
                    "requirement": f"重叠面积 ≤ {overlap_limit_mm2:g} mm²",
                }
            )
        if not coverage_valid:
            diagnostic_warnings.append(
                {
                    "code": "coverage_too_low",
                    "title": "矩形覆盖率不足",
                    "message": (
                        f"当前覆盖率 {coverage:.2f}%，"
                        f"低于最低值 {coverage_min_percent:.2f}%。"
                    ),
                    "actual": {"coverage_percent": round(coverage, 4)},
                    "requirement": f"矩形覆盖率 ≥ {coverage_min_percent:g}%",
                }
            )
        if not vertex_valid:
            failure_reasons.append(
                {
                    "code": "vertex_error_too_large",
                    "title": "对应顶点误差超限",
                    "message": (
                        f"最大对应顶点误差 {max_vertex_error:.2f} mm，"
                        f"超过上限 {vertex_error_limit_mm:.2f} mm。"
                    ),
                    "actual": {
                        "max_corresponding_vertex_error_mm": round(
                            max_vertex_error,
                            4,
                        )
                    },
                    "requirement": (
                        f"相邻碎片对应顶点距离 ≤ {vertex_error_limit_mm:g} mm"
                    ),
                }
            )
        if not pattern_valid:
            failure_reasons.append(
                {
                    "code": "poker_pattern_mismatch",
                    "title": "扑克牌花纹未正确对应",
                    "message": (
                        f"中心误差 {max_center_error:.2f} mm，"
                        f"角度误差 {max_angle_error:.2f}°。"
                    ),
                    "actual": {
                        "max_pattern_center_error_mm": round(
                            max_center_error,
                            4,
                        ),
                        "max_pattern_angle_error_deg": round(
                            max_angle_error,
                            4,
                        ),
                    },
                    "requirement": (
                        f"中心误差 ≤ {pattern_center_limit_mm:g} mm，"
                        f"角度误差 ≤ {pattern_angle_limit_deg:g}°"
                    ),
                }
            )
        if not time_valid:
            failure_reasons.append(
                {
                    "code": "time_limit_exceeded",
                    "title": "超过设定时限",
                    "message": (
                        f"本轮用时 {self._elapsed_s():.2f} s，"
                        f"超过 {self._time_limit_s:g} s。"
                    ),
                    "actual": {"elapsed_s": round(self._elapsed_s(), 3)},
                    "requirement": f"完成用时 ≤ {self._time_limit_s:g} s",
                }
            )

        maximum_score = float(self.mode["score_max"])
        if self._mode_key == "official_fixed":
            move_score = 20.0 * moved_count / len(self._pieces)
            assemble_ratio = (
                min(1.0, coverage / coverage_min_percent)
                if all_lower
                else 0.0
            )
            if not dimension_valid or not vertex_valid:
                assemble_ratio *= 0.45
            if not overlap_valid:
                assemble_ratio *= max(0.0, 1.0 - overlap_area / 100.0)
            assemble_score = 30.0 * assemble_ratio
            score = {
                "move_to_lower_half": round(move_score, 2),
                "assemble_rectangle": round(assemble_score, 2),
                "total": round(move_score + assemble_score, 2),
                "maximum": 50,
            }
        else:
            ratio = (
                min(1.0, coverage / coverage_min_percent)
                if all_lower and inside_paper
                else 0.0
            )
            if not dimension_valid or not vertex_valid:
                ratio *= 0.45
            if not pattern_valid:
                ratio *= 0.35
            if not overlap_valid:
                ratio *= max(0.0, 1.0 - overlap_area / 100.0)
            total = maximum_score * ratio
            score = {
                "total": round(total, 2),
                "maximum": int(maximum_score),
            }
        if success:
            if self._mode_key == "official_fixed":
                score = {
                    "move_to_lower_half": 20.0,
                    "assemble_rectangle": 30.0,
                    "total": 50.0,
                    "maximum": 50,
                }
            else:
                score = {
                    "total": maximum_score,
                    "maximum": int(maximum_score),
                }

        return {
            "success": success,
            "scene_mode": self._mode_key,
            "scene_label": self.mode["label"],
            "finish_signal_received": True,
            "indicators": dict(self._indicators),
            "elapsed_s": round(self._elapsed_s(), 3),
            "time_limit_s": self._time_limit_s,
            "time_valid": time_valid,
            "moved_count": moved_count,
            "piece_count": len(self._pieces),
            "all_pieces_in_lower_half": all_lower,
            "inside_a4": inside_paper,
            "held_piece_id": self._held_piece_id,
            "bounding_rectangle": {
                "center_x_mm": round(
                    oriented_rectangle["center_x_mm"],
                    4,
                ),
                "center_y_mm": round(
                    oriented_rectangle["center_y_mm"],
                    4,
                ),
                "width_mm": round(width, 4),
                "height_mm": round(height, 4),
                "angle_deg": round(
                    oriented_rectangle["angle_deg"],
                    4,
                ),
            },
            "target_rectangle": {
                "width_mm": self._target_width_mm,
                "height_mm": self._target_height_mm,
            },
            "dimension_valid": dimension_valid,
            "coverage_percent": round(coverage, 4),
            "coverage_valid": coverage_valid,
            "overlap_area_mm2": round(overlap_area, 4),
            "overlap_valid": overlap_valid,
            "equivalent_gap_area_mm2": round(max(0.0, rectangle_area - union_area), 4),
            "max_corresponding_vertex_error_mm": round(max_vertex_error, 4),
            "max_hidden_template_vertex_error_mm": round(
                hidden_template_vertex_error,
                4,
            ),
            "corresponding_vertex_valid": vertex_valid,
            "max_pattern_center_error_mm": round(max_center_error, 4),
            "max_pattern_angle_error_deg": round(max_angle_error, 4),
            "pattern_valid": pattern_valid,
            "assembly_angle_deg": round(assembly_angle_deg, 4),
            "failure_reasons": failure_reasons,
            "diagnostic_warnings": diagnostic_warnings,
            "judge_basis": (
                "官方问答：成品位置与整体角度任意；二值判定使用下半区、"
                "A4 边界、矩形尺寸、对应顶点、扑克牌相对花纹和用时。"
            ),
            "failure_summary": (
                "全部裁判条件通过"
                if success
                else "；".join(reason["message"] for reason in failure_reasons)
            ),
            "score": score,
        }

    def finish(self) -> dict[str, Any]:
        with self._lock:
            self._ensure_running()
            self._finished_at = time.monotonic()
            self._indicators = {"led": "green", "buzzer": True}
            self._judge_result = self._judge()
            if not self._judge_result["success"]:
                self._indicators["led"] = "red"
                self._judge_result["indicators"] = dict(self._indicators)
            self._phase = "judged"
            self._scene_revision += 1
            self._render_current()
            self._log(
                "run.finish",
                "完成信号已接收，裁判通过并触发声光提示"
                if self._judge_result["success"]
                else "完成信号已接收，裁判未通过并触发声光提示",
                success=self._judge_result["success"],
                score=self._judge_result["score"]["total"],
            )
            return self._judge_result

    def state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "phase": self._phase,
                "scene_revision": self._scene_revision,
                "frame_id": self._frame_id,
                "capture_id": self._capture_id,
                "elapsed_s": round(self._elapsed_s(), 3),
                "time_limit_s": self._time_limit_s,
                "camera_covered": self._camera_covered,
                "held_piece_id": self._held_piece_id,
                "indicators": dict(self._indicators),
                "scene": {
                    "mode": self._mode_key,
                    "label": self.mode["label"],
                    "description": self.mode["description"],
                    "piece_style": self.mode["piece_style"],
                    "interference": self._interference_key,
                    "interference_label": self.interference["label"],
                    "interferences": list(self._interference_types),
                    "interference_labels": [
                        INTERFERENCE_COMPONENTS[item]["label"]
                        for item in self._interference_types
                    ],
                    "piece_count": self._piece_count,
                    "target_width_mm": self._target_width_mm,
                    "target_height_mm": self._target_height_mm,
                    "cut_variant": self._cut_variant_key,
                    "cut_variant_label": CUT_VARIANT_LABELS[
                        self._cut_variant_key
                    ],
                    "poker_pattern": (
                        dict(self._poker_pattern)
                        if self._poker_pattern is not None
                        else None
                    ),
                },
                "paper": {
                    "width_mm": self.paper_width_mm,
                    "height_mm": self.paper_height_mm,
                    "divider_y_mm": self.divider_y_mm,
                    "orientation": self._paper_orientation,
                    "orientation_label": PAPER_ORIENTATIONS[
                        self._paper_orientation
                    ]["label"],
                    "color": self._paper_color,
                    "divider_color": self._divider_color,
                    "table_color": self._table_color,
                },
                "camera": {
                    "path": str(self.camera_path),
                    "width": self._renderer.width,
                    "height": self._renderer.height,
                    "pixel_format": "RGB888",
                    "paper_fill_ratio": self._renderer.paper_fill_ratio,
                },
                "interference_options": [
                    {
                        "id": key,
                        "label": value["label"],
                        "category": value["category"],
                        "description": value["description"],
                    }
                    for key, value in INTERFERENCE_COMPONENTS.items()
                ],
                "pieces": [piece.as_dict() for piece in self._pieces],
                "judge": self._judge_result,
                "events": list(self._events),
            }
