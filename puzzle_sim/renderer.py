from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps, PngImagePlugin

from .geometry import point_in_polygon, rotate


class CameraRenderer:
    def __init__(
        self,
        width: int = 1920,
        height: int = 1440,
        paper_fill_ratio: float = 0.9,
    ):
        if width < 320 or height < 320:
            raise ValueError("Camera width and height must both be at least 320 px.")
        if not 0.45 <= paper_fill_ratio <= 0.95:
            raise ValueError("Paper fill ratio must be between 0.45 and 0.95.")
        self.width = int(width)
        self.height = int(height)
        self.paper_fill_ratio = float(paper_fill_ratio)
        self.card_asset_dir = (
            Path(__file__).resolve().parents[1]
            / "assets"
            / "playing_cards"
            / "png"
        )
        self._card_texture_cache: dict[tuple[str, int, int], Image.Image] = {}

    def _mapping(
        self,
        paper_width_mm: float,
        paper_height_mm: float,
    ) -> tuple[float, float, float]:
        scale = min(
            (self.width * self.paper_fill_ratio) / paper_width_mm,
            (self.height * self.paper_fill_ratio) / paper_height_mm,
        )
        origin_x = (self.width - paper_width_mm * scale) / 2.0
        origin_y = (self.height - paper_height_mm * scale) / 2.0
        return origin_x, origin_y, scale

    @staticmethod
    def _point_to_pixel(
        point: tuple[float, float],
        origin_x: float,
        origin_y: float,
        scale: float,
    ) -> tuple[int, int]:
        return (
            round(origin_x + point[0] * scale),
            round(origin_y + point[1] * scale),
        )

    def _card_texture(
        self,
        pattern: dict[str, str] | None,
        target: dict[str, Any],
        scale: float,
    ) -> Image.Image | None:
        if not pattern:
            return None
        filename = pattern.get("asset_file")
        if not filename:
            return None
        width_px = max(2, round(float(target["width_mm"]) * scale))
        height_px = max(2, round(float(target["height_mm"]) * scale))
        cache_key = (filename, width_px, height_px)
        cached = self._card_texture_cache.get(cache_key)
        if cached is not None:
            return cached

        source_path = self.card_asset_dir / filename
        if not source_path.is_file():
            return None
        with Image.open(source_path) as opened:
            source = opened.convert("RGBA")
        flattened = Image.new("RGBA", source.size, (255, 255, 255, 255))
        flattened.alpha_composite(source)
        if width_px >= height_px and flattened.height > flattened.width:
            flattened = flattened.transpose(Image.Transpose.ROTATE_90)
        elif width_px < height_px and flattened.width > flattened.height:
            flattened = flattened.transpose(Image.Transpose.ROTATE_90)
        texture = flattened.resize(
            (width_px, height_px),
            Image.Resampling.LANCZOS,
        )
        self._card_texture_cache[cache_key] = texture
        return texture

    def _draw_poker_texture(
        self,
        image: Image.Image,
        piece: dict[str, Any],
        target: dict[str, Any],
        pattern: dict[str, str] | None,
        origin_x: float,
        origin_y: float,
        scale: float,
    ) -> bool:
        card = self._card_texture(pattern, target, scale)
        if card is None:
            return False
        template_polygon = [
            (float(point[0]), float(point[1]))
            for point in piece["template_points_mm"]
        ]
        template_center = (
            float(piece["template_center_mm"][0]),
            float(piece["template_center_mm"][1]),
        )
        radius_px = max(
            math.dist(point, template_center)
            for point in template_polygon
        ) * scale
        half = max(3, math.ceil(radius_px) + 4)
        patch_size = half * 2 + 1
        patch = Image.new("RGBA", (patch_size, patch_size), (0, 0, 0, 0))
        card_position = (
            round(half - template_center[0] * scale),
            round(half - template_center[1] * scale),
        )
        patch.paste(card, card_position)

        mask = Image.new("L", patch.size, 0)
        mask_draw = ImageDraw.Draw(mask)
        mask_draw.polygon(
            [
                (
                    round(half + (point[0] - template_center[0]) * scale),
                    round(half + (point[1] - template_center[1]) * scale),
                )
                for point in template_polygon
            ],
            fill=255,
        )
        patch.putalpha(mask)

        pose = piece["pose"]
        angle_deg = float(pose["angle_deg"])
        rotated = patch.rotate(
            -angle_deg,
            resample=Image.Resampling.BICUBIC,
            expand=False,
            center=(half, half),
        )
        destination = (
            round(origin_x + float(pose["x_mm"]) * scale - half),
            round(origin_y + float(pose["y_mm"]) * scale - half),
        )
        image.paste(rotated, destination, rotated)
        return True

    @staticmethod
    def _poker_features(
        width_mm: float,
        height_mm: float,
        pattern: dict[str, str] | None,
    ) -> list[tuple[float, float, str, float]]:
        features: list[tuple[float, float, str, float]] = []
        pattern = pattern or {"rank": "A", "suit": "spade"}
        rank = str(pattern.get("rank", "A")).upper()
        suit = str(pattern.get("suit", "spade")).lower()
        suit_color = (
            "#b32635"
            if suit in {"heart", "diamond"}
            else "#191919"
        )

        def sampled_line(
            start: tuple[float, float],
            end: tuple[float, float],
            color: str,
            radius_mm: float = 0.5,
        ) -> None:
            length = math.dist(start, end)
            steps = max(2, round(length / 0.7))
            for index in range(steps + 1):
                ratio = index / steps
                features.append(
                    (
                        start[0] + (end[0] - start[0]) * ratio,
                        start[1] + (end[1] - start[1]) * ratio,
                        color,
                        radius_mm,
                    )
                )

        def draw_pip(
            x_ratio: float,
            y_ratio: float,
            *,
            color: str = suit_color,
            scale: float = 1.0,
        ) -> None:
            center_x = width_mm * x_ratio
            center_y = height_mm * y_ratio
            radius = min(width_mm, height_mm) * 0.034 * scale
            marker = max(0.38, radius * 0.22)

            def sampled_circle(
                circle_x: float,
                circle_y: float,
                circle_radius: float,
            ) -> None:
                for step in range(18):
                    angle = 2.0 * math.pi * step / 18.0
                    features.append(
                        (
                            circle_x + math.cos(angle) * circle_radius,
                            circle_y + math.sin(angle) * circle_radius,
                            color,
                            marker,
                        )
                    )
                features.append(
                    (
                        circle_x,
                        circle_y,
                        color,
                        circle_radius * 0.62,
                    )
                )

            if suit == "diamond":
                vertices = [
                    (center_x, center_y - radius),
                    (center_x + radius * 0.72, center_y),
                    (center_x, center_y + radius),
                    (center_x - radius * 0.72, center_y),
                ]
                for index, point in enumerate(vertices):
                    sampled_line(
                        point,
                        vertices[(index + 1) % len(vertices)],
                        color,
                        marker,
                    )
                features.append((center_x, center_y, color, radius * 0.50))
            elif suit == "heart":
                sampled_circle(
                    center_x - radius * 0.36,
                    center_y - radius * 0.23,
                    radius * 0.46,
                )
                sampled_circle(
                    center_x + radius * 0.36,
                    center_y - radius * 0.23,
                    radius * 0.46,
                )
                sampled_line(
                    (center_x - radius * 0.78, center_y - radius * 0.10),
                    (center_x, center_y + radius),
                    color,
                    marker,
                )
                sampled_line(
                    (center_x + radius * 0.78, center_y - radius * 0.10),
                    (center_x, center_y + radius),
                    color,
                    marker,
                )
            elif suit == "club":
                sampled_circle(
                    center_x,
                    center_y - radius * 0.43,
                    radius * 0.43,
                )
                sampled_circle(
                    center_x - radius * 0.43,
                    center_y + radius * 0.10,
                    radius * 0.43,
                )
                sampled_circle(
                    center_x + radius * 0.43,
                    center_y + radius * 0.10,
                    radius * 0.43,
                )
                sampled_line(
                    (center_x, center_y + radius * 0.20),
                    (center_x, center_y + radius),
                    color,
                    marker,
                )
                sampled_line(
                    (center_x - radius * 0.32, center_y + radius),
                    (center_x + radius * 0.32, center_y + radius),
                    color,
                    marker,
                )
            else:
                # Spade: an upward point, two rounded shoulders and a stem.
                sampled_circle(
                    center_x - radius * 0.35,
                    center_y + radius * 0.20,
                    radius * 0.45,
                )
                sampled_circle(
                    center_x + radius * 0.35,
                    center_y + radius * 0.20,
                    radius * 0.45,
                )
                sampled_line(
                    (center_x, center_y - radius),
                    (center_x - radius * 0.78, center_y + radius * 0.20),
                    color,
                    marker,
                )
                sampled_line(
                    (center_x, center_y - radius),
                    (center_x + radius * 0.78, center_y + radius * 0.20),
                    color,
                    marker,
                )
                sampled_line(
                    (center_x, center_y + radius * 0.24),
                    (center_x, center_y + radius),
                    color,
                    marker,
                )
                sampled_line(
                    (center_x - radius * 0.30, center_y + radius),
                    (center_x + radius * 0.30, center_y + radius),
                    color,
                    marker,
                )

        # Corner indices make every generated face visibly different without
        # relying on fonts that may not exist on the embedded target.
        corner_x = width_mm * 0.105
        corner_y = height_mm * 0.13
        rank_strokes = {
            "A": 1,
            "J": 2,
            "Q": 3,
            "K": 4,
            "JOKER": 5,
        }.get(rank, max(1, min(5, int(rank) if rank.isdigit() else 1)))
        for corner_sign in (1.0, -1.0):
            base_x = corner_x if corner_sign > 0 else width_mm - corner_x
            base_y = corner_y if corner_sign > 0 else height_mm - corner_y
            direction = 1.0 if corner_sign > 0 else -1.0
            for stroke in range(rank_strokes):
                offset = (stroke - (rank_strokes - 1) / 2.0) * width_mm * 0.012
                sampled_line(
                    (base_x + offset, base_y - direction * height_mm * 0.035),
                    (base_x + offset, base_y + direction * height_mm * 0.02),
                    suit_color,
                    0.38,
                )
            draw_pip(
                base_x / width_mm,
                (base_y + direction * height_mm * 0.075) / height_mm,
                scale=0.62,
            )

        pip_layouts: dict[str, list[tuple[float, float]]] = {
            "A": [(0.50, 0.50)],
            "2": [(0.50, 0.25), (0.50, 0.75)],
            "3": [(0.50, 0.23), (0.50, 0.50), (0.50, 0.77)],
            "4": [(0.31, 0.27), (0.69, 0.27), (0.31, 0.73), (0.69, 0.73)],
            "5": [
                (0.31, 0.25),
                (0.69, 0.25),
                (0.50, 0.50),
                (0.31, 0.75),
                (0.69, 0.75),
            ],
            "6": [
                (0.31, 0.23),
                (0.69, 0.23),
                (0.31, 0.50),
                (0.69, 0.50),
                (0.31, 0.77),
                (0.69, 0.77),
            ],
            "7": [
                (0.31, 0.21),
                (0.69, 0.21),
                (0.50, 0.36),
                (0.31, 0.50),
                (0.69, 0.50),
                (0.31, 0.79),
                (0.69, 0.79),
            ],
            "8": [
                (0.31, 0.20),
                (0.69, 0.20),
                (0.50, 0.34),
                (0.31, 0.50),
                (0.69, 0.50),
                (0.50, 0.66),
                (0.31, 0.80),
                (0.69, 0.80),
            ],
            "9": [
                (0.31, 0.20),
                (0.69, 0.20),
                (0.31, 0.36),
                (0.69, 0.36),
                (0.50, 0.50),
                (0.31, 0.64),
                (0.69, 0.64),
                (0.31, 0.80),
                (0.69, 0.80),
            ],
            "10": [
                (0.31, 0.18),
                (0.69, 0.18),
                (0.50, 0.31),
                (0.31, 0.38),
                (0.69, 0.38),
                (0.31, 0.62),
                (0.69, 0.62),
                (0.50, 0.69),
                (0.31, 0.82),
                (0.69, 0.82),
            ],
        }
        if rank in pip_layouts:
            for x_ratio, y_ratio in pip_layouts[rank]:
                draw_pip(x_ratio, y_ratio, scale=1.15 if rank == "A" else 1.0)
        else:
            # Face cards and jokers use a dense two-colour centre illustration.
            # It varies by rank but is generated locally, so the controller
            # cannot rely on a preloaded complete-card template.
            frame_left = width_mm * 0.31
            frame_right = width_mm * 0.69
            frame_top = height_mm * 0.20
            frame_bottom = height_mm * 0.80
            sampled_line(
                (frame_left, frame_top),
                (frame_right, frame_top),
                "#191919",
                0.42,
            )
            sampled_line(
                (frame_right, frame_top),
                (frame_right, frame_bottom),
                "#191919",
                0.42,
            )
            sampled_line(
                (frame_right, frame_bottom),
                (frame_left, frame_bottom),
                "#191919",
                0.42,
            )
            sampled_line(
                (frame_left, frame_bottom),
                (frame_left, frame_top),
                "#191919",
                0.42,
            )
            diagonal_count = {"J": 2, "Q": 3, "K": 4, "JOKER": 5}.get(rank, 2)
            for index in range(diagonal_count):
                ratio = (index + 1) / (diagonal_count + 1)
                sampled_line(
                    (
                        frame_left,
                        frame_top + (frame_bottom - frame_top) * ratio,
                    ),
                    (
                        frame_right,
                        frame_bottom - (frame_bottom - frame_top) * ratio * 0.72,
                    ),
                    suit_color if index % 2 == 0 else "#b32635",
                    0.48,
                )
            draw_pip(0.50, 0.50, color=suit_color, scale=1.35)
        return features

    def _draw_poker_pattern(
        self,
        draw: ImageDraw.ImageDraw,
        piece: dict[str, Any],
        target: dict[str, Any],
        pattern: dict[str, str] | None,
        origin_x: float,
        origin_y: float,
        scale: float,
    ) -> None:
        template_polygon = [
            (float(point[0]), float(point[1]))
            for point in piece["template_points_mm"]
        ]
        template_center = (
            float(piece["template_center_mm"][0]),
            float(piece["template_center_mm"][1]),
        )
        pose = piece["pose"]
        pose_center = (float(pose["x_mm"]), float(pose["y_mm"]))
        angle_deg = float(pose["angle_deg"])

        for x_mm, y_mm, color, radius_mm in self._poker_features(
            float(target["width_mm"]),
            float(target["height_mm"]),
            pattern,
        ):
            if not point_in_polygon((x_mm, y_mm), template_polygon):
                continue
            local = (x_mm - template_center[0], y_mm - template_center[1])
            rotated = rotate(local, angle_deg)
            world = (rotated[0] + pose_center[0], rotated[1] + pose_center[1])
            pixel = self._point_to_pixel(world, origin_x, origin_y, scale)
            radius_px = max(1, round(radius_mm * scale))
            draw.ellipse(
                (
                    pixel[0] - radius_px,
                    pixel[1] - radius_px,
                    pixel[0] + radius_px,
                    pixel[1] + radius_px,
                ),
                fill=color,
            )

    @staticmethod
    def _apply_interference(
        image: Image.Image,
        profile: dict[str, Any],
        frame_id: int,
    ) -> Image.Image:
        rng = random.Random(frame_id * 7919 + 2026)
        brightness_jitter = float(profile["brightness_jitter"])
        if brightness_jitter > 0:
            factor = 1.0 + rng.uniform(-brightness_jitter, brightness_jitter)
            image = ImageEnhance.Brightness(image).enhance(max(0.35, factor))

        color_jitter = float(profile["color_jitter"])
        if color_jitter > 0:
            warm = rng.random() >= 0.5
            tint = Image.new(
                "RGB",
                image.size,
                "#e7a06c" if warm else "#7ba7df",
            )
            image = Image.blend(image, tint, min(0.25, color_jitter))

        shadow_strength = float(profile["shadow_strength"])
        if shadow_strength > 0:
            overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
            shadow = ImageDraw.Draw(overlay)
            center_x = rng.randint(round(image.width * 0.15), round(image.width * 0.85))
            center_y = rng.randint(round(image.height * 0.15), round(image.height * 0.75))
            radius_x = round(image.width * rng.uniform(0.28, 0.55))
            radius_y = round(image.height * rng.uniform(0.12, 0.32))
            shadow.ellipse(
                (
                    center_x - radius_x,
                    center_y - radius_y,
                    center_x + radius_x,
                    center_y + radius_y,
                ),
                fill=(0, 0, 0, round(150 * shadow_strength)),
            )
            overlay = overlay.filter(
                ImageFilter.GaussianBlur(radius=max(12, round(image.width * 0.04)))
            )
            image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")

        rotation_limit = float(profile["camera_rotation_deg"])
        if rotation_limit > 0:
            image = image.rotate(
                rng.uniform(-rotation_limit, rotation_limit),
                resample=Image.Resampling.BICUBIC,
                expand=False,
                fillcolor="#25282d",
            )

        blur = float(profile["camera_blur"])
        if blur > 0:
            image = image.filter(ImageFilter.GaussianBlur(radius=blur))

        noise_sigma = float(profile["camera_noise"])
        if noise_sigma > 0:
            noise = Image.effect_noise(image.size, noise_sigma)
            noise = ImageOps.colorize(noise, "#202227", "#e0e3e7")
            blend = min(0.22, noise_sigma / 100.0)
            image = Image.blend(image, noise, blend)
        return image

    @staticmethod
    def _save(
        image: Image.Image,
        scene: dict[str, Any],
        destination_path: Path,
    ) -> None:
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text("simulator", "E puzzle simulated overhead camera")
        metadata.add_text("coordinate_origin", "A4 top-left")
        metadata.add_text("coordinate_unit", "mm")
        metadata.add_text(
            "paper_size_mm",
            f"{scene['paper']['width_mm']:g}x{scene['paper']['height_mm']:g}",
        )
        metadata.add_text(
            "paper_fill_ratio",
            f"{scene['camera']['paper_fill_ratio']:.4f}",
        )
        metadata.add_text("scene_mode", str(scene["mode"]))
        metadata.add_text("frame_id", str(scene["frame_id"]))
        temporary = destination_path.with_suffix(destination_path.suffix + ".tmp")
        image.save(
            temporary,
            format="PNG",
            pnginfo=metadata,
            compress_level=4,
        )
        temporary.replace(destination_path)

    def render(self, scene: dict[str, Any], destination: str | Path) -> None:
        destination_path = Path(destination)
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        frame_id = int(scene["frame_id"])

        if scene["camera_covered"]:
            image = Image.new("RGB", (self.width, self.height), "#090b0e")
            noise = Image.effect_noise((self.width, self.height), 4.0)
            noise = ImageOps.colorize(noise, "#060708", "#17191d")
            image = Image.blend(image, noise, 0.22)
            self._save(image, scene, destination_path)
            return

        paper = scene["paper"]
        paper_width = float(paper["width_mm"])
        paper_height = float(paper["height_mm"])
        origin_x, origin_y, scale = self._mapping(paper_width, paper_height)
        image = Image.new(
            "RGB",
            (self.width, self.height),
            str(paper.get("table_color", "#292c30")),
        )
        draw = ImageDraw.Draw(image)

        paper_left = round(origin_x)
        paper_top = round(origin_y)
        paper_right = round(origin_x + paper_width * scale)
        paper_bottom = round(origin_y + paper_height * scale)
        shadow = max(4, round(scale * 1.4))
        draw.rounded_rectangle(
            (
                paper_left + shadow,
                paper_top + shadow,
                paper_right + shadow,
                paper_bottom + shadow,
            ),
            radius=max(2, round(scale)),
            fill="#17191c",
        )
        draw.rectangle(
            (paper_left, paper_top, paper_right, paper_bottom),
            fill=str(paper.get("color", "#8fabc4")),
            outline="#d7e0e8",
            width=max(2, round(scale * 0.35)),
        )
        divider_y = round(origin_y + float(paper["divider_y_mm"]) * scale)
        draw.line(
            (paper_left, divider_y, paper_right, divider_y),
            fill=str(paper.get("divider_color", "#17202a")),
            width=max(2, round(scale * 0.9)),
        )

        style = scene["piece_style"]
        for piece in scene["pieces"]:
            if piece["held"]:
                continue
            polygon = [
                self._point_to_pixel(tuple(point), origin_x, origin_y, scale)
                for point in piece["world_points_mm"]
            ]
            fill = "#f2cf67" if style == "solid" else "#f3f1e9"
            outline = "#574410" if style == "solid" else "#292929"
            draw.polygon(
                polygon,
                fill=fill,
                outline=outline,
                width=max(2, round(scale * 0.45)),
            )
            if style == "poker":
                textured = self._draw_poker_texture(
                    image,
                    piece,
                    scene["target"],
                    scene.get("poker_pattern"),
                    origin_x,
                    origin_y,
                    scale,
                )
                if not textured:
                    self._draw_poker_pattern(
                        draw,
                        piece,
                        scene["target"],
                        scene.get("poker_pattern"),
                        origin_x,
                        origin_y,
                        scale,
                    )
                draw.line(
                    polygon + [polygon[0]],
                    fill=outline,
                    width=max(2, round(scale * 0.45)),
                    joint="curve",
                )

        image = self._apply_interference(
            image,
            scene["interference"],
            frame_id,
        )
        self._save(image, scene, destination_path)
