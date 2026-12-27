"""Video that comes late, unevenly and sometimes broken, like the one of the real car.

The camera takes a picture every 47 ms, but now and then the Wi-Fi holds pictures up and then delivers them all
together. The program knows only when a picture came, not when it was taken. So a driver that is perfect with
punctual pictures can still think that it left the road. Here the pictures are held up at the same moments as
in our recorded race, and they are read by the same rules as in src/car.
"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

from src.car.broken_picture import BLOCK_PX
from src.car.camera_stream import CATCH_UP_S, GAP_S
from src.car.session import LATE_S
from src.core.types import Pose
from src.sim.simulator import Simulator

RECORDED_RACE = Path(__file__).resolve().parents[2] / "docs/races/real-car-1/commands.csv"
PICTURE_S = 0.047      # [measured] between two pictures of the camera
BUSY_S = 0.045         # [measured] how long the program works on one picture, on our laptop
MOTOR_S = 0.04         # [estimated] from the program to the wheels
WAY_S = 0.10           # [estimated] from the camera to the program. All together about 0.21 s, as measured
HELD_UP_S = 0.07       # a longer gap than this in the recorded race was a hold-up
DECODE_S = 0.009       # [estimated] between pictures that come together


class LateVideo:
    """Use it like the simulator: read() a picture, then send() a command.

    The simulated car must have command_latency_s = MOTOR_S: the rest of the delay is made here.
    """

    def __init__(self, sim: Simulator, seconds: float, hold_ups: np.ndarray) -> None:
        self._sim = sim
        self._taken_s = PICTURE_S * np.arange(1, int(seconds / PICTURE_S) + 1)
        self._comes_s = arrivals(self._taken_s, hold_ups)
        self._poses: dict[int, Pose] = {}      # where the car was when each picture was taken
        self._last = -1                        # the last picture that was read
        self._now_s = self._busy_s = 0.0

    def read(self) -> tuple[float, np.ndarray | None] | None:
        """When the newest picture came, and the picture: None if it is late. Nothing after the last one."""
        after = self._last + 1
        if after == len(self._comes_s):
            return None
        if self._comes_s[after] > self._now_s + LATE_S:
            self._busy_s = 0.0
            self._go_to(self._now_s + LATE_S)
            return self._now_s, None
        self._busy_s = BUSY_S
        self._go_to(max(self._now_s, self._comes_s[after]))
        if self._last >= 0 and self._comes_s[self._newest()] - self._comes_s[self._last] > GAP_S:
            self._go_to(self._now_s + CATCH_UP_S)
        self._last = self._newest()
        return float(self._comes_s[self._last]), self._sim.look(self._poses[self._last])

    def send(self, wheel_pct: float, speed_pct: float) -> None:
        """The command goes out when the program has finished with the picture."""
        self._go_to(self._now_s + self._busy_s)
        self._sim.send(wheel_pct, speed_pct)

    def _newest(self) -> int:
        return int(np.searchsorted(self._comes_s, self._now_s + 1e-9, side="right")) - 1

    def _go_to(self, time_s: float) -> None:
        """The world goes on, and the camera takes its pictures."""
        for k in np.flatnonzero((self._taken_s > self._now_s) & (self._taken_s <= time_s)):
            self._sim.move_to(self._taken_s[k])
            self._poses[int(k)] = self._sim.ground_truth().pose
        self._sim.move_to(time_s)
        self._now_s = time_s


class BrokenVideo:
    """Another video, but every few seconds its pictures lose parts, for 0.3 to 0.9 s."""

    def __init__(self, video: LateVideo, seconds: float, seed: int) -> None:
        self._video, self._rng = video, np.random.default_rng(seed)
        self._good: np.ndarray | None = None
        self._broken_s: list[tuple[float, float]] = []
        start_s = 3.0
        while start_s < seconds:
            end_s = start_s + self._rng.uniform(0.3, 0.9)
            self._broken_s.append((start_s, end_s))
            start_s = end_s + self._rng.uniform(2, 5)

    def read(self) -> tuple[float, np.ndarray | None] | None:
        news = self._video.read()
        if news is None or news[1] is None:
            return news
        time_s, picture = news
        if self._good is not None and any(a <= time_s < b for a, b in self._broken_s):
            return time_s, lose_parts(picture, self._good, self._rng)
        self._good = picture
        return news

    def send(self, wheel_pct: float, speed_pct: float) -> None:
        self._video.send(wheel_pct, speed_pct)


def lose_parts(picture: np.ndarray, old: np.ndarray, rng: np.random.Generator,
               share: float = 0.6) -> np.ndarray:
    """What the decoder shows after a lost packet: in many blocks there is a part of an older picture,
    from beside this place, and too bright or too dark."""
    broken = picture.copy()
    rows, columns = picture.shape[0] // BLOCK_PX, picture.shape[1] // BLOCK_PX
    for row, column in np.argwhere(rng.random((rows, columns)) < share):
        y = min(max(0, row * BLOCK_PX + rng.integers(-32, 33)), (rows - 1) * BLOCK_PX)
        x = min(max(0, column * BLOCK_PX + rng.integers(-48, 49)), (columns - 1) * BLOCK_PX)
        block = old[y:y + BLOCK_PX, x:x + BLOCK_PX].astype(int) + rng.integers(-25, 26)
        broken[row * BLOCK_PX:(row + 1) * BLOCK_PX,
               column * BLOCK_PX:(column + 1) * BLOCK_PX] = np.clip(block, 0, 255)
    return broken


def arrivals(taken_s: np.ndarray, hold_ups: np.ndarray) -> np.ndarray:
    """When each picture comes. hold_ups: (from, to) in seconds. All that should come between them comes
    at their end, one right after the other."""
    comes_s = np.asarray(taken_s) + WAY_S
    for start_s, end_s in hold_ups:
        comes_s[(comes_s > start_s) & (comes_s < end_s)] = end_s
    for k in range(1, len(comes_s)):
        comes_s[k] = max(comes_s[k], comes_s[k - 1] + DECODE_S)
    return comes_s


def recorded_hold_ups(seconds: float, seed: int, path: Path = RECORDED_RACE) -> np.ndarray:
    """The long gaps between pictures in a piece of our recorded race. Each seed takes another piece."""
    with open(path, encoding="utf-8", newline="") as file:
        time_s = np.array([float(row["time"]) for row in csv.DictReader(file)])
    time_s -= np.random.default_rng(seed).uniform(0, max(0.0, time_s[-1] - seconds))
    gaps = np.column_stack([time_s[:-1], time_s[1:]])
    return gaps[(gaps[:, 1] - gaps[:, 0] > HELD_UP_S) & (gaps[:, 0] > 0)]
