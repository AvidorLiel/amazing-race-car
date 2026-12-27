"""Draw the road, the yellow center line, wheel % and speed % on a video from the car.

    python -m tools.overlay media/6.mp4

Makes runs/overlay-<video name>/ with raw.mp4, overlay.mp4 and commands.csv, one row for each
picture of the video. Nothing is sent to a car. The video was driven by someone else, so our
commands do not move this car: every picture is decided by itself, without memory.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from src.car.session import describe
from src.control.lane_driver import load_driver_config, with_speed
from src.control.race_driver import RaceDriver
from src.core.config import load_config
from src.core.types import WHEEL_STRAIGHT
from src.perception.overlay import draw_race
from src.planning.speed_profile import load_race_config
from src.recorder.run_recorder import RunRecorder

HOLD_FRAMES = 5   # when the road is not seen, keep the last command this long, then stop


class PictureDriver(RaceDriver):
    """The race driver without memory of the pictures before."""

    def decide(self, time_s: float, frame: np.ndarray, late_s: float = 0.0) -> tuple[float, float]:
        self._path = np.empty((0, 2))
        return super().decide(time_s, frame, late_s)


@dataclass(frozen=True)
class Result:
    frames: int
    road: int          # pictures where the road between the borders was found
    driven: int        # pictures with a command of their own


def overlay(video: str, folder: Path, driver: RaceDriver) -> Result:
    capture = cv2.VideoCapture(video)
    if not capture.isOpened():
        raise OSError(f"cannot open {video}")
    fps = capture.get(cv2.CAP_PROP_FPS) or 25.0
    frames = road = driven = 0
    missed, command = HOLD_FRAMES, (WHEEL_STRAIGHT, 0.0)
    try:
        with RunRecorder(folder, fps, wait=True) as recorder:
            while True:
                ok, frame = capture.read()
                if not ok:
                    break
                time_s = frames / fps
                new = driver.decide(time_s, frame)
                road += driver.road.found
                if driver.goal is not None:
                    missed, command = 0, new
                    driven += 1
                else:
                    missed += 1
                    command = command if missed <= HOLD_FRAMES else (WHEEL_STRAIGHT, 0.0)
                recorder.add(time_s, frame, draw_race(frame, driver, *command), *command,
                             describe(driver, frame, armed=True))
                frames += 1
        if recorder.error:
            raise OSError(recorder.error)
    finally:
        capture.release()
    return Result(frames, road, driven)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video")
    parser.add_argument("--speed", type=float, default=80.0, help="speed limit in %%")
    args = parser.parse_args()
    config = load_config("configs/sim.yaml")
    settings = with_speed(load_driver_config("configs/driver.yaml"), args.speed, config.car)
    driver = PictureDriver(settings, config.car, config.camera,
                           load_race_config("configs/race.yaml"))
    folder = Path("runs") / f"overlay-{Path(args.video).stem}"
    if folder.exists():
        raise SystemExit(f"{folder} already exists. Rename or delete it first.")
    result = overlay(args.video, folder, driver)
    if not result.frames:
        raise SystemExit("the video has no readable frames")
    print(f"pictures             {result.frames}")
    print(f"road found           {100 * result.road / result.frames:.0f}%")
    print(f"wheel and speed set  {100 * result.driven / result.frames:.0f}%")
    print(f"saved {folder}")


if __name__ == "__main__":
    main()
