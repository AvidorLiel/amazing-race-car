"""Tells marker lines from pencil, dirt and noise, on the bird's-eye view.

Pencil differs from marker in two ways: it is lighter, and it is thinner. So every pixel gets two numbers:
- darkness: 0 like the sheet around it, 1 black. The light in the room does not change it. On real videos
  marker is above 0.9 near the car. Pencil on our own track is up to 0.6.
- ink: the average darkness in a square of 7 mm around it. A line far away is blurred and looks gray, but the
  ink is all still there, only spread out: at every distance marker has about 0.3 or more. Pencil mostly has
  less than 0.15, and up to 0.25 where strokes cross or in a dark corner.

Two thresholds (hysteresis, as in the Canny edge detector). A pixel that is dark and has enough ink is a line
for sure. A pixel that is only a little dark counts just right next to a sure one: that is the soft edge of a
marker line. So pencil is dropped, also where it touches marker and would join two dashes into one long line.

The board shines. A window or a lamp in front of the car makes bright stripes on it, and the board between two
stripes looks like a line. So first of all, what is brighter than the board is cut down to its brightness.
"""
from __future__ import annotations

import cv2
import numpy as np

from src.perception.bev import FAR_CM, PX_PER_CM

MAX_LINE_WIDTH_CM = 1.8        # a wider dark area is a shadow or a thing. Far lines look this wide
MIN_INK = 0.22                 # for a sure pixel. Higher is less sensitive
INK_SQUARE_PX = 7
FADE_CM, SURE_DARKNESS = (12.0, 32.0), (0.5, 0.25)  # for a sure pixel, near and far
LOW_DARKNESS = 0.2             # for a pixel next to a sure one
EDGE_PX = 3                    # how far from the sure pixel that may be
MIN_CONTRAST = 18              # gray levels. Less than this is camera noise
DARKEST_SHEET = 40             # on a darker one, darkness would be mostly noise
NOT_GLARE = 0.75               # share of the picture that is at most as bright as the board
BESIDE_LINE_PX = (5, 20)       # from a line to the clean board beside it
MIN_BESIDE_PX = 50
GLARE = 1.3                    # brighter than that, times this, is cut off. Then the board beside a bright stripe
                               # is at most 0.23 dark: too little for a sure pixel at any distance


def find_ink(flat: np.ndarray, visible: np.ndarray, min_ink: float = MIN_INK,
             light_lines: bool = False) -> np.ndarray:
    """1 where there is a thin line, else 0. light_lines: look for light ones on a dark sheet."""
    gray = cv2.cvtColor(flat if light_lines else without_glare(flat, visible), cv2.COLOR_BGR2GRAY)
    sheet = _without_lines(gray, visible, light_lines)
    contrast = cv2.subtract(gray, sheet) if light_lines else cv2.subtract(sheet, gray)
    brighter = gray if light_lines else sheet
    darkness = contrast / np.maximum(brighter, DARKEST_SHEET).astype(np.float32)
    darkness[(contrast <= MIN_CONTRAST) | ~visible] = 0
    ink = cv2.blur(darkness, (INK_SQUARE_PX, INK_SQUARE_PX))
    ahead_cm = FAR_CM - np.arange(len(gray)) / PX_PER_CM
    sure = (darkness > np.interp(ahead_cm, FADE_CM, SURE_DARKNESS)[:, None]) & (ink > min_ink)
    reach = np.ones((2 * EDGE_PX + 1, 2 * EDGE_PX + 1), np.uint8)
    return cv2.dilate(sure.astype(np.uint8), reach) & (darkness > LOW_DARKNESS).astype(np.uint8)


def without_glare(flat: np.ndarray, visible: np.ndarray) -> np.ndarray:
    """Nothing is more than GLARE times as bright as the board."""
    board = np.quantile(flat[::4, ::4][visible[::4, ::4]], NOT_GLARE, axis=0)
    return np.minimum(flat, GLARE * board).astype(np.uint8)


def board_color(flat: np.ndarray, visible: np.ndarray, ink: np.ndarray) -> np.ndarray:
    """The board is what the lines are drawn on: the usual color a little beside them. Most of the picture
    may be the floor of the room."""
    near, too_near = (cv2.dilate(ink, np.ones((2 * reach + 1, 2 * reach + 1), np.uint8)) > 0
                      for reach in (BESIDE_LINE_PX[1], BESIDE_LINE_PX[0]))
    beside = (near & ~too_near & visible)[::3, ::3]
    if beside.sum() < MIN_BESIDE_PX:
        return np.full(3, 255.0)
    return np.median(flat[::3, ::3][beside], axis=0)


def _without_lines(gray: np.ndarray, visible: np.ndarray, light_lines: bool) -> np.ndarray:
    """The sheet as if nothing thin was drawn on it: a closing, or an opening for light lines.

    What lies outside the camera picture is left out. Otherwise its edge would look like a line.
    """
    size = round(MAX_LINE_WIDTH_CM * PX_PER_CM) | 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
    first, second = (cv2.erode, cv2.dilate) if light_lines else (cv2.dilate, cv2.erode)
    unseen = 255 if light_lines else 0
    half = first(np.where(visible, gray, np.uint8(unseen)), kernel)
    half[~visible] = 255 - unseen
    return second(half, kernel)
