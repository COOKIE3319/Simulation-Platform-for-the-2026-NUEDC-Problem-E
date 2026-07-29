from __future__ import annotations

from controller_sdk import SimPlatform


def main() -> None:
    platform = SimPlatform()
    print("device:", platform.ping())
    platform.reset(mode="field_white", interference="mild", piece_count=3)
    platform.start()
    image = platform.camera.read()
    print("camera frame:", image.size, image.mode)
    print("latest image:", platform.camera.last_capture["path"])
    print("phase:", platform.debug_state()["phase"])


if __name__ == "__main__":
    main()
