"""Measure how far up or down the camera looks, from a recorded drive.

    python -m tools.camera_angle                  the last drive in runs/
    python -m tools.camera_angle some/raw.mp4     another one

On a straight the two borders are parallel. So in the picture they meet at the horizon, and the
height of that point tells the angle of the camera. Every picture of a straight gives an answer,
and we take the middle one. It is worth a check for each car: the same model can differ by degrees.
"""
from __future__ import annotations

import argparse
import math
from collections.abc import Iterable
from pathlib import Path

import numpy as np

from src.control.lane_driver import load_driver_config
from src.core.config import CameraConfig, load_config
from src.perception.bev import BirdsEyeView
from src.perception.road import RoadSegmenter
from tools.calibrate_camera import video_frames

MIN_LENGTH_CM = 12.0           # of the piece of border that is seen
MAX_BEND_CM = 0.3              # how far a straight border may be from a straight line
MIN_PICTURES = 15
FINE_DEG = 1.0                 # the driver manages with an error this big, see benchmark/race.md


def measure(frames: Iterable[np.ndarray], camera: CameraConfig, lane_cm: float) -> list[float]:
    """pitch_down_deg by each picture in which both borders are straight."""
    segmenter, view, angles = RoadSegmenter(camera, lane_cm), None, []
    for frame in frames:
        view = view or BirdsEyeView(camera, (frame.shape[1], frame.shape[0]))
        road = segmenter.segment(view.warp(frame), view)
        if not (_is_straight(road.left) and _is_straight(road.right)):
            continue
        (left_slope, left), (right_slope, right) = [
            np.polyfit(y, x, 1) for x, y in (view.to_frame(road.left).T,
                                             view.to_frame(road.right).T)]
        if right_slope - left_slope < 0.1:           # side by side: they do not meet ahead
            continue
        horizon = (left - right) / (right_slope - left_slope) * camera.width_px / frame.shape[1]
        angles.append(math.degrees(math.atan((camera.cy_px - horizon) / camera.fy_px)))
    return angles


def _is_straight(border: np.ndarray) -> bool:
    if len(border) < 3 or np.linalg.norm(border[-1] - border[0]) < MIN_LENGTH_CM:
        return False
    away = border - border.mean(0)
    across = np.linalg.svd(away, full_matrices=False)[2][1]
    return bool(np.abs(away @ across).max() < MAX_BEND_CM)


def advice(angles: list[float], settings_deg: float) -> str:
    if len(angles) < MIN_PICTURES:
        return f"Only {len(angles)} pictures of a straight road. Drive along a straight, and record it."
    angle = float(np.median(angles))
    found = (f"{len(angles)} pictures of a straight road: the camera looks "
             f"{abs(angle):.1f} degrees {'up' if angle < 0 else 'down'}.")
    if abs(angle - settings_deg) <= FINE_DEG:
        return f"{found}\nThat fits the settings ({settings_deg}). Nothing to change."
    return (f"{found}\nThe settings do not fit this car. In configs/sim.yaml, under camera, set "
            f"pitch_down_deg: {angle:.1f}")


def last_drive(folder: str | Path = "runs") -> Path:
    videos = sorted(Path(folder).glob("*/raw.mp4"), key=lambda path: path.stat().st_mtime)
    if not videos:
        raise SystemExit(f"No recorded drive in {folder}")
    return videos[-1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video", nargs="?", help="raw.mp4 of a drive. Default: the last one")
    video = parser.parse_args().video or last_drive()
    print("looking at", video)
    camera = load_config("configs/sim.yaml").camera
    lane_cm = load_driver_config("configs/driver.yaml").lane_width_cm
    print(advice(measure(video_frames(str(video)), camera, lane_cm), camera.pitch_down_deg))


if __name__ == "__main__":
    main()
