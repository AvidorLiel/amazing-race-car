"""Does the picture stand still? Then the car stands too."""
from __future__ import annotations

import cv2
import numpy as np

# How much the small floor picture changes from one frame to the next, in gray levels. In the
# recordings of the real cars it is 0.1-0.4 while the car stands and 2-20 while it drives.
STANDING = 0.6


def small_floor(frame: np.ndarray) -> np.ndarray:
    """The floor half of the picture, small and smooth, so noise does not look like motion."""
    gray = cv2.cvtColor(frame[frame.shape[0] // 2:], cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, (160, 45), interpolation=cv2.INTER_AREA)


def change(before: np.ndarray, now: np.ndarray) -> float:
    return float(cv2.absdiff(now, before).mean())
