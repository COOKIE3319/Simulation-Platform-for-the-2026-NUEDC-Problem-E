from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from urllib.request import Request, urlopen

from PIL import Image, ImageStat

from controller_sdk.sim_device import SimPlatform
from puzzle_sim import PuzzleSimulator, SimulationError
from puzzle_sim.bridge import DeviceBridge
from puzzle_sim.geometry import polygon_area, rotate
from puzzle_sim.web import ControllerProcessManager, WebConsoleServer


class PuzzleSimulatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.runtime_dir = Path(self.temporary.name)
        self.simulator = PuzzleSimulator(
            self.runtime_dir,
            seed=2026,
            camera_width=480,
            camera_height=680,
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_camera_capture_outputs_real_png(self) -> None:
        covered_state = self.simulator.state()
        self.assertTrue(covered_state["camera_covered"])
        with Image.open(self.simulator.camera_path) as covered:
            self.assertLess(sum(ImageStat.Stat(covered).mean) / 3.0, 30.0)
        capture = self.simulator.capture()
        self.assertEqual(capture["pixel_format"], "RGB888")
        self.assertEqual(capture["capture_id"], 1)
        self.assertFalse(self.simulator.state()["camera_covered"])
        image_path = Path(capture["path"])
        self.assertTrue(image_path.is_file())
        with Image.open(image_path) as image:
            self.assertEqual(image.format, "PNG")
            self.assertEqual(image.size, (480, 680))
            self.assertEqual(image.mode, "RGB")

    def test_pick_and_place_uses_a4_millimetre_coordinates(self) -> None:
        state = self.simulator.state()
        piece = state["pieces"][0]
        source = piece["pose"]
        target = piece["target_pose"]
        picked = self.simulator.pick(source["x_mm"], source["y_mm"])
        self.assertEqual(picked["piece_id"], 0)
        self.assertTrue(self.simulator.state()["pieces"][0]["held"])
        placed = self.simulator.place(
            target["x_mm"],
            target["y_mm"],
            target["angle_deg"],
        )
        self.assertFalse(placed["held"])
        self.assertAlmostEqual(placed["pose"]["x_mm"], target["x_mm"])

    def test_place_supports_rotation_delta_for_camera_derived_pose(self) -> None:
        piece = self.simulator.state()["pieces"][0]
        source = piece["pose"]
        self.simulator.pick(source["x_mm"], source["y_mm"])
        placed = self.simulator.place(
            source["x_mm"],
            source["y_mm"],
            17.5,
            angle_mode="delta",
        )
        expected = (source["angle_deg"] + 17.5 + 180.0) % 360.0 - 180.0
        self.assertAlmostEqual(placed["pose"]["angle_deg"], expected, places=4)

    def test_exact_solution_passes_judge(self) -> None:
        for piece in self.simulator.state()["pieces"]:
            source = piece["pose"]
            target = piece["target_pose"]
            self.simulator.pick(source["x_mm"], source["y_mm"])
            self.simulator.place(
                target["x_mm"],
                target["y_mm"],
                target["angle_deg"],
            )
        result = self.simulator.finish()
        self.assertTrue(result["success"])
        self.assertEqual(result["moved_count"], 4)
        self.assertAlmostEqual(result["coverage_percent"], 100.0, places=3)
        self.assertLess(result["overlap_area_mm2"], 0.02)
        self.assertEqual(result["score"]["total"], 50.0)
        self.assertEqual(result["indicators"]["led"], "green")
        self.assertTrue(result["indicators"]["buzzer"])
        self.assertEqual(result["failure_reasons"], [])
        self.assertEqual(result["failure_summary"], "全部裁判条件通过")

    def test_globally_rotated_solution_passes_judge(self) -> None:
        state = self.simulator.reset(
            seed=2026,
            paper_orientation="portrait",
            interferences=[],
        )
        target_centers = [
            (
                piece["target_pose"]["x_mm"],
                piece["target_pose"]["y_mm"],
            )
            for piece in state["pieces"]
        ]
        assembly_center = (
            sum(point[0] for point in target_centers) / len(target_centers),
            sum(point[1] for point in target_centers) / len(target_centers),
        )
        global_angle = 17.0
        for piece, target_center in zip(state["pieces"], target_centers):
            relative = (
                target_center[0] - assembly_center[0],
                target_center[1] - assembly_center[1],
            )
            rotated = rotate(relative, global_angle)
            destination = (
                assembly_center[0] + rotated[0],
                assembly_center[1] + rotated[1],
            )
            source = piece["pose"]
            self.simulator.pick(source["x_mm"], source["y_mm"])
            self.simulator.place(
                destination[0],
                destination[1],
                global_angle,
            )
        result = self.simulator.finish()
        self.assertTrue(result["success"])
        self.assertAlmostEqual(
            result["bounding_rectangle"]["angle_deg"],
            global_angle,
            places=2,
        )
        self.assertAlmostEqual(
            result["assembly_angle_deg"],
            global_angle,
            places=2,
        )

    def test_landscape_a4_and_pure_colours_are_configurable(self) -> None:
        state = self.simulator.reset(
            paper_orientation="landscape",
            paper_color="#90a8c0",
            divider_color="#123456",
            table_color="#303030",
        )
        self.assertEqual(state["paper"]["width_mm"], 297.0)
        self.assertEqual(state["paper"]["height_mm"], 210.0)
        self.assertEqual(state["paper"]["divider_y_mm"], 105.0)
        self.assertEqual(state["paper"]["orientation"], "landscape")
        self.assertEqual(state["paper"]["color"], "#90a8c0")
        self.assertEqual(state["paper"]["divider_color"], "#123456")
        self.assertEqual(state["paper"]["table_color"], "#303030")
        for piece in state["pieces"]:
            self.assertLessEqual(
                max(point[1] for point in piece["world_points_mm"]),
                105.0,
            )

    def test_invalid_paper_colour_is_rejected(self) -> None:
        with self.assertRaisesRegex(SimulationError, "#RRGGBB"):
            self.simulator.reset(paper_color="blue")

    def test_poker_face_is_randomised_without_a_known_template(self) -> None:
        patterns = {
            tuple(
                sorted(
                    self.simulator.reset(
                        seed=seed,
                        mode="field_poker",
                        interference="none",
                        piece_count=4,
                    )["scene"]["poker_pattern"].items()
                )
            )
            for seed in range(8)
        }
        self.assertGreaterEqual(len(patterns), 4)

    def test_local_playing_card_deck_contains_all_54_faces(self) -> None:
        asset_dir = (
            Path(__file__).resolve().parents[1]
            / "assets"
            / "playing_cards"
            / "png"
        )
        manifest = json.loads(
            (asset_dir / "manifest.json").read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["card_count"], 54)
        self.assertEqual(len(manifest["cards"]), 54)
        self.assertEqual(
            len({card["file"] for card in manifest["cards"]}),
            54,
        )
        for card in manifest["cards"]:
            self.assertTrue((asset_dir / card["file"]).is_file())

    def test_poker_camera_uses_selected_local_card_face(self) -> None:
        state = self.simulator.reset(
            seed=5,
            mode="field_poker",
            interference="none",
            piece_count=4,
        )
        pattern = state["scene"]["poker_pattern"]
        asset_path = (
            Path(__file__).resolve().parents[1]
            / "assets"
            / "playing_cards"
            / "png"
            / pattern["asset_file"]
        )
        self.assertTrue(asset_path.is_file())

        capture = self.simulator.capture()
        self.assertTrue(Path(capture["path"]).is_file())
        cached_files = {
            cache_key[0]
            for cache_key in self.simulator._renderer._card_texture_cache
        }
        self.assertIn(pattern["asset_file"], cached_files)

    def test_finish_without_moving_fails_judge(self) -> None:
        result = self.simulator.finish()
        self.assertFalse(result["success"])
        self.assertEqual(result["moved_count"], 0)
        self.assertEqual(result["indicators"]["led"], "red")
        reason_codes = {
            reason["code"]
            for reason in result["failure_reasons"]
        }
        self.assertIn("pieces_not_in_lower_half", reason_codes)
        self.assertIn("只有 0/4 片", result["failure_summary"])

    def test_custom_time_limit_is_applied_and_reported(self) -> None:
        state = self.simulator.reset(time_limit_s=7.5)
        self.assertEqual(state["time_limit_s"], 7.5)
        self.assertEqual(self.simulator.start()["time_limit_s"], 7.5)

        for piece in self.simulator.state()["pieces"]:
            source = piece["pose"]
            target = piece["target_pose"]
            self.simulator.pick(source["x_mm"], source["y_mm"])
            self.simulator.place(
                target["x_mm"],
                target["y_mm"],
                target["angle_deg"],
            )

        self.simulator._started_at = time.monotonic() - 8.0
        result = self.simulator.finish()
        self.assertFalse(result["success"])
        self.assertFalse(result["time_valid"])
        self.assertEqual(result["time_limit_s"], 7.5)
        reason_codes = {
            reason["code"]
            for reason in result["failure_reasons"]
        }
        self.assertEqual(reason_codes, {"time_limit_exceeded"})
        self.assertIn("超过 7.5 s", result["failure_summary"])

    def test_custom_time_limit_rejects_out_of_range_values(self) -> None:
        for value in (0, 3600.1):
            with self.subTest(value=value):
                with self.assertRaisesRegex(
                    SimulationError,
                    "裁判时限必须在 1～3600 秒之间",
                ):
                    self.simulator.reset(time_limit_s=value)

    def test_interference_types_can_be_combined_independently(self) -> None:
        selected = [
            "camera_noise",
            "shadow",
            "place_position_error",
        ]
        state = self.simulator.reset(interferences=selected)
        self.assertEqual(state["scene"]["interference"], "custom")
        self.assertEqual(state["scene"]["interferences"], selected)
        self.assertEqual(
            state["scene"]["interference_labels"],
            ["图像噪声", "局部阴影", "放置坐标误差"],
        )
        profile = self.simulator.interference
        self.assertEqual(profile["camera_noise"], 9.0)
        self.assertEqual(profile["shadow_strength"], 0.2)
        self.assertEqual(profile["place_sigma_mm"], 1.2)
        self.assertEqual(profile["camera_blur"], 0.18)
        self.assertEqual(profile["pick_sigma_mm"], 0.0)

    def test_empty_interference_selection_means_no_interference(self) -> None:
        state = self.simulator.reset(
            interferences=["camera_blur", "pick_failure"],
        )
        self.assertEqual(state["scene"]["interference"], "custom")
        state = self.simulator.reset(interferences=[])
        self.assertEqual(state["scene"]["interference"], "none")
        self.assertEqual(state["scene"]["interferences"], [])
        self.assertEqual(state["scene"]["interference_label"], "无干扰")

    def test_unknown_interference_type_is_rejected(self) -> None:
        with self.assertRaisesRegex(SimulationError, "未知干扰类型"):
            self.simulator.reset(interferences=["rain"])

    def test_field_scene_constraints_cover_two_to_four_pieces(self) -> None:
        for count in (2, 3, 4):
            state = self.simulator.reset(
                seed=3000 + count,
                mode="field_white",
                interference="none",
                piece_count=count,
            )
            self.assertEqual(state["scene"]["piece_count"], count)
            self.assertGreaterEqual(state["scene"]["target_width_mm"], 90)
            self.assertLessEqual(state["scene"]["target_width_mm"], 120)
            self.assertGreaterEqual(state["scene"]["target_height_mm"], 50)
            self.assertLessEqual(state["scene"]["target_height_mm"], 90)
            self.assertIn(
                state["scene"]["cut_variant"],
                {
                    "single_oblique",
                    "non_intersecting",
                    "cross",
                    "t_shape",
                    "double_t",
                },
            )
            width = state["scene"]["target_width_mm"]
            height = state["scene"]["target_height_mm"]
            total_area = 0.0
            for piece, source_piece in zip(
                state["pieces"],
                self.simulator._pieces,
            ):
                self.assertLessEqual(piece["edge_count"], 5)
                self.assertGreaterEqual(min(piece["edge_lengths_mm"]), 20.0)
                polygon = source_piece.template_points
                total_area += polygon_area(polygon)
                has_outer_edge = any(
                    (
                        abs(first[0]) <= 1e-6
                        and abs(second[0]) <= 1e-6
                    )
                    or (
                        abs(first[0] - width) <= 1e-6
                        and abs(second[0] - width) <= 1e-6
                    )
                    or (
                        abs(first[1]) <= 1e-6
                        and abs(second[1]) <= 1e-6
                    )
                    or (
                        abs(first[1] - height) <= 1e-6
                        and abs(second[1] - height) <= 1e-6
                    )
                    for first, second in zip(
                        polygon,
                        polygon[1:] + polygon[:1],
                    )
                )
                self.assertTrue(has_outer_edge)
            self.assertAlmostEqual(total_area, width * height, places=4)

    def test_field_cut_topologies_are_randomised_automatically(self) -> None:
        variants: set[str] = set()
        for count in (3, 4):
            for seed in range(1, 41):
                state = self.simulator.reset(
                    seed=seed,
                    mode="field_white",
                    interferences=[],
                    piece_count=count,
                )
                variants.add(state["scene"]["cut_variant"])
        self.assertTrue(
            {
                "non_intersecting",
                "cross",
                "t_shape",
                "double_t",
            }.issubset(variants)
        )

    def test_cross_cut_has_one_internal_four_piece_intersection(self) -> None:
        state = self.simulator.reset(
            seed=7,
            mode="field_white",
            interferences=[],
            piece_count=4,
        )
        self.assertEqual(state["scene"]["cut_variant"], "cross")
        width = state["scene"]["target_width_mm"]
        height = state["scene"]["target_height_mm"]
        occurrences: dict[tuple[float, float], int] = {}
        for piece in self.simulator._pieces:
            for point in piece.template_points:
                key = (round(point[0], 5), round(point[1], 5))
                occurrences[key] = occurrences.get(key, 0) + 1
        common_points = [
            point
            for point, occurrence_count in occurrences.items()
            if occurrence_count == 4
            and 0.0 < point[0] < width
            and 0.0 < point[1] < height
        ]
        self.assertEqual(len(common_points), 1)

    def test_t_cut_is_two_cuts_and_three_pieces(self) -> None:
        state = self.simulator.reset(
            seed=5,
            mode="field_white",
            interferences=[],
            piece_count=3,
        )
        self.assertEqual(state["scene"]["cut_variant"], "t_shape")
        self.assertEqual(state["scene"]["piece_count"], 3)

    def test_poker_mode_exact_solution_passes_pattern_judge(self) -> None:
        self.simulator.reset(
            seed=88,
            mode="field_poker",
            interference="none",
            piece_count=4,
        )
        for piece in self.simulator.state()["pieces"]:
            source = piece["pose"]
            target = piece["target_pose"]
            self.simulator.pick(source["x_mm"], source["y_mm"])
            self.simulator.place(
                target["x_mm"],
                target["y_mm"],
                target["angle_deg"],
            )
        result = self.simulator.finish()
        self.assertTrue(result["success"])
        self.assertTrue(result["pattern_valid"])
        self.assertEqual(result["score"]["total"], 30.0)

    def test_poker_mode_rejects_pattern_angle_mismatch(self) -> None:
        self.simulator.reset(
            seed=89,
            mode="field_poker",
            interference="none",
            piece_count=4,
        )
        for index, piece in enumerate(self.simulator.state()["pieces"]):
            source = piece["pose"]
            target = piece["target_pose"]
            self.simulator.pick(source["x_mm"], source["y_mm"])
            self.simulator.place(
                target["x_mm"],
                target["y_mm"],
                5.0 if index == 0 else target["angle_deg"],
            )
        result = self.simulator.finish()
        self.assertFalse(result["success"])
        self.assertFalse(result["pattern_valid"])
        self.assertGreater(result["max_pattern_angle_error_deg"], 3.0)
        reason_codes = {
            reason["code"]
            for reason in result["failure_reasons"]
        }
        self.assertIn("poker_pattern_mismatch", reason_codes)

    def test_place_interference_changes_executed_place_pose(self) -> None:
        self.simulator.reset(
            seed=99,
            interferences=[
                "place_position_error",
                "place_angle_error",
            ],
        )
        piece = self.simulator.state()["pieces"][0]
        self.simulator.pick(piece["pose"]["x_mm"], piece["pose"]["y_mm"])
        placed = self.simulator.place(105.0, 220.0, 0.0)
        actual = placed["pose"]
        total_error = (
            abs(actual["x_mm"] - 105.0)
            + abs(actual["y_mm"] - 220.0)
            + abs(actual["angle_deg"])
        )
        self.assertGreater(total_error, 0.01)


class DeviceBridgeTests(unittest.TestCase):
    def test_replaceable_camera_and_motion_adapter(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            simulator = PuzzleSimulator(
                temporary,
                seed=7,
                camera_width=480,
                camera_height=680,
            )
            bridge = DeviceBridge(simulator, port=0)
            bridge.start()
            try:
                host, port = bridge.address
                platform = SimPlatform(host, port)
                self.assertEqual(platform.ping()["protocol_version"], 1)
                reset_state = platform.reset(
                    interferences=["camera_noise", "shadow"],
                )
                self.assertEqual(
                    reset_state["scene"]["interferences"],
                    ["camera_noise", "shadow"],
                )
                image = platform.camera.read()
                self.assertEqual(image.size, (480, 680))
                state = platform.debug_state()
                piece = state["pieces"][0]
                platform.motion.pick(
                    piece["pose"]["x_mm"],
                    piece["pose"]["y_mm"],
                )
                platform.motion.place(
                    piece["target_pose"]["x_mm"],
                    piece["target_pose"]["y_mm"],
                    piece["target_pose"]["angle_deg"],
                )
                self.assertFalse(platform.debug_state()["pieces"][0]["held"])
            finally:
                bridge.close()

    def test_web_one_click_launches_public_controller_scaffold(self) -> None:
        project_dir = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temporary:
            simulator = PuzzleSimulator(
                Path(temporary) / "runtime",
                seed=2026,
            )
            simulator.reset(
                seed=2026,
                mode="official_fixed",
                interference="none",
            )
            bridge = DeviceBridge(simulator, port=0)
            bridge.start()
            host, port = bridge.address
            manager = ControllerProcessManager(project_dir, host, port)
            web = WebConsoleServer(
                simulator,
                project_dir / "static",
                port=0,
                controller_manager=manager,
            )
            web.start()
            try:
                web_host, web_port = web.address
                request = Request(
                    f"http://{web_host}:{web_port}/api/controller/run",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(request, timeout=5.0) as response:
                    started = json.load(response)
                self.assertTrue(started["ok"])
                self.assertEqual(started["result"]["phase"], "running")

                state = None
                deadline = time.monotonic() + 20.0
                while time.monotonic() < deadline:
                    with urlopen(
                        f"http://{web_host}:{web_port}/api/state",
                        timeout=5.0,
                    ) as response:
                        state = json.load(response)["result"]
                    if state["controller"]["phase"] != "running":
                        break
                    time.sleep(0.1)
                self.assertIsNotNone(state)
                self.assertEqual(state["controller"]["phase"], "failed")
                self.assertNotEqual(state["controller"]["exit_code"], 0)
                self.assertIsNone(state["judge"])
                self.assertIn(
                    "Recognition algorithm is not included",
                    "\n".join(state["controller"]["log_tail"]),
                )
            finally:
                web.close()
                bridge.close()


if __name__ == "__main__":
    unittest.main()
