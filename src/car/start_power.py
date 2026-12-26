"""Finds out by itself how much motor power this car needs to start moving.

That depends on the car, on its battery and on the floor: the same command moves one car and not
another, and after a minute of driving it may stop moving the first one too. So when the car should
drive but its picture stands still, the power goes up a little at a time until the picture moves.
"""
from __future__ import annotations

from collections import deque
from statistics import median

import cv2
import numpy as np

# How much the small floor picture changes from one frame to the next, in gray levels. In the
# recordings of the real cars it is 0.1-0.3 while the car stands and 2-20 while it drives.
STANDING = 0.6
PICTURES = 5            # the middle one of so many changes counts, so one bad picture does not matter
WAIT_S = 0.5            # the command, the motor and the video need some time too
RAISE_EVERY_S = 0.1     # one more step of power
MAX_EXTRA = 12
VIDEO_DELAY_S = 0.2     # what moved the car was sent this long before we see it move
FORGET_S = 2.0          # after standing without power this long, start from the beginning


def small_floor(frame: np.ndarray) -> np.ndarray:
    """The floor half of the picture, small and smooth, so noise does not look like motion."""
    gray = cv2.cvtColor(frame[frame.shape[0] // 2:], cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, (160, 45), interpolation=cv2.INTER_AREA)


class StartPower:
    def __init__(self) -> None:
        self.extra = 0                                   # steps of power to add
        self._before: np.ndarray | None = None
        self._changes: deque[float] = deque(maxlen=PICTURES)
        self._waiting_s: float | None = None             # power is on and nothing moves, since then
        self._resting_s: float | None = None             # no power, since then
        self._raises: list[float] = []                   # when each step was added

    def see(self, time_s: float, frame: np.ndarray, speed_pct: float) -> int:
        """Give it every new picture and the speed that is being sent. Returns the extra power."""
        now = small_floor(frame)
        if self._before is not None and self._before.shape == now.shape:
            self._changes.append(float(cv2.absdiff(now, self._before).mean()))
        self._before = now
        if speed_pct == 0:
            self._waiting_s = None
            self._resting_s = time_s if self._resting_s is None else self._resting_s
            if time_s - self._resting_s > FORGET_S:
                self.extra, self._raises = 0, []
            return self.extra
        self._resting_s = None
        if len(self._changes) < PICTURES or median(self._changes) > STANDING:
            self._keep_what_moved_it(time_s)
            self._waiting_s = None
        elif self._waiting_s is None:
            self._waiting_s = time_s
        elif time_s - self._waiting_s > WAIT_S and self.extra < MAX_EXTRA \
                and (not self._raises or time_s - self._raises[-1] >= RAISE_EVERY_S):
            self.extra += 1
            self._raises.append(time_s)
        return self.extra

    def _keep_what_moved_it(self, time_s: float) -> None:
        """The last steps were added only because the video is late: take them back."""
        while self._raises and self._raises[-1] > time_s - VIDEO_DELAY_S:
            self._raises.pop()
            self.extra -= 1
        self._raises.clear()
