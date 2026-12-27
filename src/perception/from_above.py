"""Draws the floor from above in the corner of the picture, like the small map in a football game.

The driver itself works on this view (src/perception/bev.py). So the map shows what it really sees.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import cv2
import numpy as np

from src.core.types import WHEEL_STRAIGHT
from src.perception.bev import FAR_CM, HALF_WIDTH_CM, NEAR_CM, PX_PER_CM

if TYPE_CHECKING:
    from src.control.lane_driver import LaneDriver

SIDE_CM, BEHIND_CM = 15.0, 4.0   # how much floor the map shows on each side, and behind the rear axle
HEIGHT_SHARE = 0.44              # of the picture. The road itself is lower than that
CAR_CM = ((5.4, 1.6), (5.4, -1.6), (-1.4, -1.6), (-1.4, 1.6))         # corners: (forward, right)
WHEELS_CM = ((4.0, 1.5), (4.0, -1.5), (0.0, 1.5), (0.0, -1.5))        # the front ones turn
WHEEL_CM, TURN_DEG = (0.9, 0.35), 25.0                                # half length, half width
DARK, WHITE, BLACK = (60, 45, 40), (255, 255, 255), (0, 0, 0)
GREEN, RED, YELLOW, ORANGE = (0, 220, 0), (0, 0, 255), (0, 255, 255), (0, 140, 255)
GREEN_SHARE = 0.4


def draw_from_above(image: np.ndarray, frame: np.ndarray, driver: LaneDriver, wheel: float) -> None:
    """Add the map to the top right corner. Green: the road. Red: its borders. Yellow: the line."""
    view, estimate, road = driver.view(frame), driver.estimate, getattr(driver, "road", None)
    flat = view.warp(frame)
    flat[~view.visible] = DARK
    if road is not None and road.mask.shape == view.visible.shape:
        paint = flat.copy()
        paint[road.mask] = GREEN
        cv2.addWeighted(paint, GREEN_SHARE, flat, 1 - GREEN_SHARE, 0, dst=flat)
    left = round((HALF_WIDTH_CM - SIDE_CM) * PX_PER_CM)
    under_the_car = np.full((round((NEAR_CM + BEHIND_CM) * PX_PER_CM), flat.shape[1], 3), DARK, np.uint8)
    floor = np.vstack([flat, under_the_car])[:, left:-left].copy()

    def line(points: np.ndarray, color: tuple, closed: bool = False, fill: bool = False) -> None:
        pixels = np.round(view.to_pixels(points) - [left, 0]).astype(np.int32)
        if fill:
            cv2.fillPoly(floor, [pixels], color, cv2.LINE_AA)
        elif len(pixels) >= 2:
            cv2.polylines(floor, [pixels], closed, color, 5, cv2.LINE_AA)

    if road is not None:
        line(road.left, RED)
        line(road.right, RED)
    if estimate.found:
        line(estimate.path, YELLOW)
    elif estimate.wall_path is not None:
        line(estimate.wall_path, ORANGE)
    line(np.array(CAR_CM), WHITE, fill=True)
    for k, place in enumerate(WHEELS_CM):
        turn = np.radians(TURN_DEG * (wheel - WHEEL_STRAIGHT) / WHEEL_STRAIGHT) if k < 2 else 0.0
        ahead, right = np.array([np.cos(turn), np.sin(turn)]), np.array([-np.sin(turn), np.cos(turn)])
        line(np.array([np.array(place) + a * WHEEL_CM[0] * ahead + b * WHEEL_CM[1] * right
                       for a, b in ((1, 1), (1, -1), (-1, -1), (-1, 1))]), BLACK, fill=True)

    height = round(image.shape[0] * HEIGHT_SHARE)
    width = round(height * floor.shape[1] / floor.shape[0])
    gap = image.shape[0] // 60
    small = cv2.resize(floor, (width, height), interpolation=cv2.INTER_AREA)
    image[gap:gap + height, -gap - width:image.shape[1] - gap] = small
    cv2.rectangle(image, (image.shape[1] - gap - width, gap), (image.shape[1] - gap - 1, gap + height - 1),
                  WHITE, max(1, image.shape[0] // 240))
