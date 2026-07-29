#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path


PROGRAM_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PROGRAM_DIR.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from controller_sdk.sim_device import SimPlatform  # noqa: E402
from puzzle_controller.runner import ControllerConfig, PuzzleController  # noqa: E402
from puzzle_sim.core import INTERFERENCE_COMPONENTS  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="E 题独立拼图程序（仿真设备适配器）")
    parser.add_argument(
        "--mode",
        choices=("official_fixed", "field_white", "field_poker"),
        default="official_fixed",
    )
    parser.add_argument(
        "--interference",
        choices=tuple(INTERFERENCE_COMPONENTS),
        action="append",
        default=[],
        help="启用一种干扰；可重复传入以组合多种干扰。",
    )
    parser.add_argument("--pieces", type=int, choices=(2, 3, 4), default=4)
    parser.add_argument(
        "--paper-orientation",
        choices=("portrait", "landscape"),
        default="portrait",
    )
    parser.add_argument("--paper-color", default="#8fabc4")
    parser.add_argument("--divider-color", default="#17202a")
    parser.add_argument("--table-color", default="#292c30")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument(
        "--time-limit",
        type=float,
        default=120.0,
        help="裁判时限，单位秒，范围 1～3600（默认 120）。",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9909)
    parser.add_argument(
        "--debug-dir",
        default=str(PROGRAM_DIR / "output" / "latest"),
    )
    parser.add_argument(
        "--no-reset",
        action="store_true",
        help="使用网页中当前已布置的题面，不在运行前重置。",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    platform = SimPlatform(args.host, args.port, timeout_s=8.0)
    ping = platform.ping()
    print(
        f"已连接仿真设备 {ping['device']}，协议 v{ping['protocol_version']}"
    )
    if not args.no_reset:
        platform.reset(
            seed=args.seed,
            mode=args.mode,
            interferences=args.interference,
            paper_orientation=args.paper_orientation,
            paper_color=args.paper_color,
            divider_color=args.divider_color,
            table_color=args.table_color,
            piece_count=args.pieces,
            time_limit_s=args.time_limit,
        )
    platform.start()
    controller = PuzzleController(
        platform.camera,
        platform.motion,
        ControllerConfig(debug_dir=args.debug_dir),
    )
    result = controller.run()
    return 0 if result.judge.get("success") else 2


if __name__ == "__main__":
    raise SystemExit(main())
