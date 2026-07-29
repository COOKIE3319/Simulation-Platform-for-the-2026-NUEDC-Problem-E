from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

Point = tuple[float, float]
Polygon = list[Point]


def add(a: Point, b: Point) -> Point:
    return a[0] + b[0], a[1] + b[1]


def sub(a: Point, b: Point) -> Point:
    return a[0] - b[0], a[1] - b[1]


def scale(point: Point, value: float) -> Point:
    return point[0] * value, point[1] * value


def cross(a: Point, b: Point) -> float:
    return a[0] * b[1] - a[1] * b[0]


def rotate(point: Point, angle_deg: float) -> Point:
    angle = math.radians(angle_deg)
    cosine = math.cos(angle)
    sine = math.sin(angle)
    return (
        point[0] * cosine - point[1] * sine,
        point[0] * sine + point[1] * cosine,
    )


def transform(points: Sequence[Point], x: float, y: float, angle_deg: float) -> Polygon:
    return [add(rotate(point, angle_deg), (x, y)) for point in points]


def signed_area(points: Sequence[Point]) -> float:
    area = 0.0
    for index, point in enumerate(points):
        following = points[(index + 1) % len(points)]
        area += point[0] * following[1] - following[0] * point[1]
    return area / 2.0


def polygon_area(points: Sequence[Point]) -> float:
    return abs(signed_area(points))


def ensure_positive(points: Sequence[Point]) -> Polygon:
    polygon = list(points)
    return polygon if signed_area(polygon) >= 0 else list(reversed(polygon))


def centroid(points: Sequence[Point]) -> Point:
    area_factor = signed_area(points) * 6.0
    if abs(area_factor) < 1e-9:
        count = max(1, len(points))
        return (
            sum(point[0] for point in points) / count,
            sum(point[1] for point in points) / count,
        )

    x_sum = 0.0
    y_sum = 0.0
    for index, point in enumerate(points):
        following = points[(index + 1) % len(points)]
        factor = point[0] * following[1] - following[0] * point[1]
        x_sum += (point[0] + following[0]) * factor
        y_sum += (point[1] + following[1]) * factor
    return x_sum / area_factor, y_sum / area_factor


def bounds(points: Iterable[Point]) -> tuple[float, float, float, float]:
    polygon = list(points)
    xs = [point[0] for point in polygon]
    ys = [point[1] for point in polygon]
    return min(xs), min(ys), max(xs), max(ys)


def point_in_polygon(point: Point, polygon: Sequence[Point]) -> bool:
    inside = False
    x, y = point
    previous = polygon[-1]
    for current in polygon:
        x1, y1 = previous
        x2, y2 = current
        on_edge = abs(cross(sub(current, previous), sub(point, previous))) < 1e-7
        within_edge = (
            min(x1, x2) - 1e-7 <= x <= max(x1, x2) + 1e-7
            and min(y1, y2) - 1e-7 <= y <= max(y1, y2) + 1e-7
        )
        if on_edge and within_edge:
            return True
        if (y1 > y) != (y2 > y):
            crossing_x = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < crossing_x:
                inside = not inside
        previous = current
    return inside


def _line_intersection(
    segment_a: Point,
    segment_b: Point,
    line_a: Point,
    line_b: Point,
) -> Point:
    segment_vector = sub(segment_b, segment_a)
    line_vector = sub(line_b, line_a)
    denominator = cross(line_vector, segment_vector)
    if abs(denominator) < 1e-9:
        return segment_b
    factor = cross(line_vector, sub(line_a, segment_a)) / denominator
    return add(segment_a, scale(segment_vector, factor))


def clip_convex(subject: Sequence[Point], clip: Sequence[Point]) -> Polygon:
    output = list(subject)
    orientation = 1.0 if signed_area(clip) >= 0 else -1.0

    for edge_index, clip_a in enumerate(clip):
        clip_b = clip[(edge_index + 1) % len(clip)]
        source = output
        output = []
        if not source:
            break

        previous = source[-1]
        previous_inside = (
            orientation * cross(sub(clip_b, clip_a), sub(previous, clip_a)) >= -1e-7
        )
        for current in source:
            current_inside = (
                orientation * cross(sub(clip_b, clip_a), sub(current, clip_a)) >= -1e-7
            )
            if current_inside:
                if not previous_inside:
                    output.append(_line_intersection(previous, current, clip_a, clip_b))
                output.append(current)
            elif previous_inside:
                output.append(_line_intersection(previous, current, clip_a, clip_b))
            previous = current
            previous_inside = current_inside
    return output


def intersection_area(first: Sequence[Point], second: Sequence[Point]) -> float:
    clipped = clip_convex(first, second)
    return polygon_area(clipped) if len(clipped) >= 3 else 0.0

