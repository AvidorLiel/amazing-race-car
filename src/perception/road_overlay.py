"""Draws the segmented road on top of the camera frame."""
from __future__ import annotations

import cv2
import numpy as np

from src.core.road import Road
from src.perception.bev import BirdsEyeView
from src.perception.road import region_of_interest

GREEN, RED, WHITE = (0, 220, 0), (0, 0, 255), (255, 255, 255)
GREEN_SHARE = 0.4


def draw_road(image: np.ndarray, road: Road, view: BirdsEyeView) -> np.ndarray:
    """Green: the road region. Red: its black edges. Thin white: the part of the frame in use."""
    result = image.copy()
    thickness = max(2, image.shape[1] // 250)
    region = _outlines(road.mask, view)
    if region:
        x, y, w, h = cv2.boundingRect(np.vstack(region))
        x, y = max(x, 0), max(y, 0)
        part = result[y:y + h, x:x + w]             # blend only where the road is: faster
        paint = part.copy()
        cv2.fillPoly(paint, region, GREEN, offset=(-x, -y))
        cv2.addWeighted(paint, GREEN_SHARE, part, 1 - GREEN_SHARE, 0, dst=part)
    cv2.polylines(result, _outlines(region_of_interest(view), view), True, WHITE, 1)
    for edge in (road.left, road.right):
        if len(edge) >= 2:
            line = np.round(view.to_frame(edge)).astype(np.int32)
            cv2.polylines(result, [line], False, RED, thickness)
    return result


def _outlines(mask: np.ndarray, view: BirdsEyeView) -> list[np.ndarray]:
    """Borders of a yes/no area of the bird's-eye view, as polygons in the camera frame."""
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    return [np.round(view.to_frame(view.to_floor(contour[:, 0]))).astype(np.int32)
            for contour in contours if len(contour) >= 3]
