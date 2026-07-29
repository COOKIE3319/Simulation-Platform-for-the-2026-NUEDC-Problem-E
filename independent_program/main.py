from __future__ import annotations

from pathlib import Path

from puzzle_controller.maix_device import MaixCamera, MaixUartMotion
from puzzle_controller.runner import ControllerConfig, PuzzleController


def main() -> None:
    camera = MaixCamera()
    motion = MaixUartMotion(115200)
    controller = PuzzleController(
        camera,
        motion,
        ControllerConfig(debug_dir=Path("/tmp/puzzle_controller")),
    )
    controller.run()


if __name__ == "__main__":
    main()
