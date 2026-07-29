from __future__ import annotations

import argparse
import signal
import threading
from pathlib import Path

from puzzle_sim import PuzzleSimulator
from puzzle_sim.bridge import DeviceBridge
from puzzle_sim.web import ControllerProcessManager, WebConsoleServer


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="E 题拼图装置软件仿真平台")
    parser.add_argument("--web-host", default="127.0.0.1")
    parser.add_argument("--web-port", type=int, default=8877)
    parser.add_argument("--device-host", default="127.0.0.1")
    parser.add_argument("--device-port", type=int, default=9909)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--camera-width", type=int, default=1920)
    parser.add_argument("--camera-height", type=int, default=1440)
    parser.add_argument(
        "--camera-paper-fill",
        type=float,
        default=0.9,
        help="A4 在相机画面中的最大边占比，范围 0.45～0.95。",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    project_dir = Path(__file__).resolve().parent
    simulator = PuzzleSimulator(
        project_dir / "runtime",
        seed=args.seed,
        camera_width=args.camera_width,
        camera_height=args.camera_height,
        camera_paper_fill=args.camera_paper_fill,
    )
    device_bridge = DeviceBridge(
        simulator,
        host=args.device_host,
        port=args.device_port,
    )
    device_host, device_port = device_bridge.address
    controller_manager = ControllerProcessManager(
        project_dir,
        device_host,
        device_port,
    )
    web_console = WebConsoleServer(
        simulator,
        project_dir / "static",
        host=args.web_host,
        port=args.web_port,
        controller_manager=controller_manager,
    )
    stop_event = threading.Event()

    def stop(_signal_number: int, _frame: object) -> None:
        stop_event.set()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    device_bridge.start()
    web_console.start()
    web_host, web_port = web_console.address
    print(f"Web console:  http://{web_host}:{web_port}", flush=True)
    print(f"Device bridge: tcp://{device_host}:{device_port}", flush=True)
    print(f"Camera image:  {simulator.camera_path}", flush=True)
    print("Press Ctrl-C to stop.", flush=True)

    try:
        stop_event.wait()
    finally:
        web_console.close()
        device_bridge.close()


if __name__ == "__main__":
    main()
