"""Find pictures that lost a part on the way from the car.

The camera sends the video in blocks of 16 x 16 pixels. When a Wi-Fi packet is lost, the decoder fills
its blocks with old or wrong parts, until the next complete picture. Two things give that away:

- The brightness jumps on the borders between the blocks, all over the picture. In a good picture a
  jump on such a border is as rare as three pixels beside it.
- When nothing came after some row, the decoder repeats that row down to the bottom: only stripes.
"""
from __future__ import annotations

import cv2
import numpy as np

BLOCK_PX = 16
JUMP = 8                  # levels of brightness more than right beside the border, on both sides
MOST_JUMPS = 0.04         # In 25,000 pictures from real cars: whole ones up to 0.03, broken ones 0.04 to 0.17
FEW_JUMPS = 0.02          # right after a broken picture. In our four real races 89 to 98% of the pictures have less
STRIPE_ROWS = 64          # so many rows that are all the same are no accident
SAME = 3                  # levels of brightness that a column may change on the way down
MOST_STRIPES = 0.6        # share of the columns. In real pictures: whole ones up to 0.53, stripes from 0.75
PLAIN = 12                # an empty wall is also the same from row to row, but it has no pattern to repeat
GOOD_IN_A_ROW = 2


class PictureCheck:
    """Which pictures may steer the car. After a broken one the next ones are built on it: the borders
    of the blocks fade, but the damage stays. So then only the second clean picture in a row counts."""

    def __init__(self) -> None:
        self._clean = GOOD_IN_A_ROW

    def is_good(self, frame: np.ndarray) -> bool:
        limit = MOST_JUMPS if self._clean >= GOOD_IN_A_ROW else FEW_JUMPS
        self._clean = 0 if is_broken(frame, limit) else self._clean + 1
        return self._clean >= GOOD_IN_A_ROW


def is_broken(frame: np.ndarray, most_jumps: float = MOST_JUMPS) -> bool:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.int16)
    extra = [_jumps(g, BLOCK_PX) - _jumps(g, BLOCK_PX + 3) for g in (gray, gray.T)]
    return bool(np.mean(extra) > most_jumps) or _has_stripes(gray)


def _jumps(gray: np.ndarray, first: int) -> float:
    """On which share of the columns first, first + 16, ... does the brightness jump?"""
    before, last, new, after = (gray[:, first + k:gray.shape[1] - 1 + k:BLOCK_PX] for k in (-2, -1, 0, 1))
    beside = np.maximum(np.abs(last - before), np.abs(after - new))
    return float((np.abs(new - last) > beside + JUMP).mean())


def _has_stripes(gray: np.ndarray) -> bool:
    strips = len(gray) // STRIPE_ROWS
    part = gray[len(gray) - strips * STRIPE_ROWS:, ::4].reshape(strips, STRIPE_ROWS, -1)
    same = part.max(1) - part.min(1) <= SAME
    return any(row.mean() > MOST_STRIPES and strip[0][row].std() > PLAIN
               for row, strip in zip(same, part))
