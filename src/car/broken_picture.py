"""Find pictures that lost a part on the way from the car.

The camera sends the video in blocks of 16 x 16 pixels. When a Wi-Fi packet is lost, the decoder fills
its blocks with old or wrong parts, until the next complete picture. Then the brightness jumps on the
borders between the blocks, all over the picture. In a good picture a jump on such a border is as rare
as three pixels beside it.
"""
from __future__ import annotations

import cv2
import numpy as np

BLOCK_PX = 16
JUMP = 8                  # levels of brightness more than right beside the border, on both sides
MOST_JUMPS = 0.04         # In 25,000 pictures from real cars: whole ones up to 0.03, broken ones 0.04 to 0.17


def is_broken(frame: np.ndarray) -> bool:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.int16)
    extra = [_jumps(g, BLOCK_PX) - _jumps(g, BLOCK_PX + 3) for g in (gray, gray.T)]
    return bool(np.mean(extra) > MOST_JUMPS)


def _jumps(gray: np.ndarray, first: int) -> float:
    """On which share of the columns first, first + 16, ... does the brightness jump?"""
    before, last, new, after = (gray[:, first + k:gray.shape[1] - 1 + k:BLOCK_PX] for k in (-2, -1, 0, 1))
    beside = np.maximum(np.abs(last - before), np.abs(after - new))
    return float((np.abs(new - last) > beside + JUMP).mean())
