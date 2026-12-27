"""Draws what the detector found on top of the camera frame."""
from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

import cv2
import numpy as np

from src.perception.bev import BirdsEyeView
from src.perception.from_above import draw_from_above
from src.perception.lane import LaneEstimate
from src.perception.obstacles import TrackedObstacle
from src.perception.road_overlay import draw_road

if TYPE_CHECKING:
    from src.control.lane_driver import LaneDriver

YELLOW, ORANGE, GREEN = (0, 255, 255), (0, 140, 255), (0, 220, 0)
WHITE = (255, 255, 255)


def draw_lane(frame: np.ndarray, estimate: LaneEstimate, view: BirdsEyeView) -> np.ndarray:
    """Yellow: center line from dashes. Orange: guessed from a solid line. Green: dashes used."""
    image = frame.copy()
    thickness = max(2, frame.shape[1] // 250)
    if estimate.wall_path is not None and len(estimate.wall_path) >= 2:
        _line(image, view.to_frame(estimate.wall_path), ORANGE, thickness)
    if estimate.found:
        _line(image, view.to_frame(estimate.path), YELLOW, thickness)
    for dash in estimate.dashes:
        x, y = view.to_frame(dash.center[None])[0]
        cv2.circle(image, (round(float(x)), round(float(y))), 3 * thickness, GREEN, thickness)
    return image


def draw_race(frame: np.ndarray, driver: LaneDriver, wheel: float, speed: float) -> np.ndarray:
    """The picture that Ex4 asks for: road, yellow center line, wheel % and speed %."""
    view, road = driver.view(frame), getattr(driver, "road", None)
    image = draw_road(frame, road, view) if road is not None else frame
    image = draw_lane(image, driver.estimate, view)
    scale = image.shape[1] / 1280
    text = f"wheel {wheel:.0f}%   speed {speed:.0f}%"
    for color, width in (((0, 0, 0), 9), (YELLOW, 3)):
        cv2.putText(image, text, (round(24 * scale), round(62 * scale)), cv2.FONT_HERSHEY_SIMPLEX,
                    1.6 * scale, color, max(1, round(width * scale)), cv2.LINE_AA)
    draw_from_above(image, frame, driver, wheel)
    return image


def draw_obstacles(image: np.ndarray, obstacles: Iterable[TrackedObstacle],
                   behavior: str) -> None:
    """Add a box around every obstacle in view, and what the car is doing about them."""
    scale = image.shape[1] / 1280
    thickness = max(1, round(3 * scale))
    for obstacle in obstacles:
        if obstacle.box is None:
            continue
        left, top, right, bottom = obstacle.box
        cv2.rectangle(image, (left, top), (right, bottom), WHITE, thickness)
        cv2.putText(image, f"{obstacle.kind} {obstacle.confidence:.1f}",
                    (left, bottom + round(28 * scale)), cv2.FONT_HERSHEY_SIMPLEX, 0.8 * scale,
                    WHITE, thickness, cv2.LINE_AA)
    cv2.putText(image, behavior, (round(20 * scale), image.shape[0] - round(24 * scale)),
                cv2.FONT_HERSHEY_SIMPLEX, 1.4 * scale, WHITE, thickness, cv2.LINE_AA)


def _line(image: np.ndarray, points: np.ndarray, color: tuple, thickness: int) -> None:
    cv2.polylines(image, [np.round(points).astype(np.int32)], False, color, thickness, cv2.LINE_AA)
