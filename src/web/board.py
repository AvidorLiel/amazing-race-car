"""The boards of the simulator from above, with the car on them.

Only people see this. The driver gets nothing from here: it knows only what the camera sees.
"""
from __future__ import annotations

from collections import deque
from functools import lru_cache

import cv2
import numpy as np

from src.core.config import load_config
from src.sim.simulator import Simulator
from src.sim.track import load_track
from src.web.video import encode
from tools.car import SIM_CONFIG

TRACKS = ("white_1", "pink_1", "pink_2")  # the first one is the default
PX_PER_CM = 9.0
LINE_POINTS = 400
JUMP_CM = 15.0           # nobody watched for a moment: do not join the two ends
BLUE = (190, 90, 20)


class Board:
    def __init__(self, sim: Simulator) -> None:
        self._sim = sim
        self._line: deque[np.ndarray] = deque(maxlen=LINE_POINTS)  # where the car was, in cm

    def draw(self) -> np.ndarray:
        view = self._sim.top_view(PX_PER_CM)
        here = self._sim.ground_truth().pose.position()
        if not self._line or np.linalg.norm(here - self._line[-1]) > 0.5:
            self._line.append(here)
        points = list(self._line)
        for a, b in zip(points, points[1:]):
            if np.linalg.norm(b - a) < JUMP_CM:
                cv2.line(view, _pixel(a), _pixel(b), BLUE, 4, cv2.LINE_AA)
        if view.shape[1] < view.shape[0]:  # lying on its side it fits a phone better
            view = cv2.rotate(view, cv2.ROTATE_90_CLOCKWISE)
        return view


@lru_cache
def start_picture(track: str) -> bytes:
    """The board with the car on its start line, as a JPEG. For choosing a board."""
    sim = Simulator(load_config(SIM_CONFIG), load_track(track_file(track)))
    return encode(Board(sim).draw(), width_px=1440)


def track_file(track: str) -> str:
    return f"tracks/{track}.yaml"


def _pixel(point: np.ndarray) -> tuple[int, int]:
    x, y = np.round(point * PX_PER_CM).astype(int)
    return int(x), int(y)
