"""Measures the car's real speed from the dashes that pass under the camera.

Between two pictures a dash comes nearer by exactly as much as the car drove. Comparing that to
the driver's own guess tells how much faster or slower this car is than its settings say.
"""
from __future__ import annotations

import math
from collections import deque

import numpy as np

from src.core.types import Pose
from src.perception.lane import Dash

ENOUGH_CM = 12.0               # of driving, before the answer is corrected
FIRST_TRUST, LAST_TRUST = 0.8, 0.12  # how much of each correction to take: less every time
STRAIGHT = 0.94                # cosine: only dashes that lie along the car, about 20 degrees
MAX_BEND = 0.03                # radians per cm: only where the car drives almost straight
STEADY_PICTURES, STEADY = 8, 0.2  # compare only at a steady speed. While it changes, a delay
                                  # that is longer than believed looks like a slower car
SETTINGS_ARE_FINE = 0.05       # a smaller difference is within the error of this measurement
LIMITS = (0.5, 2.0)            # a car is not further off its settings than this
MAX_WAIT_S = 0.07              # only pictures right after each other: dashes look alike
MIN_MOVE_CM = 0.4
NEAR_CM, SIDE_CM, SAME_LENGTH_CM = 1.9, 0.8, 0.3  # is it the same dash?


class Speedometer:
    def __init__(self) -> None:
        self.measured = 1.0    # real speed divided by the speed in the settings
        self._speeds: deque[float] = deque(maxlen=STEADY_PICTURES)
        self._bends: deque[float] = deque(maxlen=5)
        self._dashes: tuple[Dash, ...] = ()
        self._pose = Pose(0, 0, 0)
        self._time_s = -np.inf
        self._guessed_cm = self._seen_cm = 0.0
        self._trust = FIRST_TRUST

    @property
    def share(self) -> float:
        """The same, to use: 1 unless the difference is clear."""
        return self.measured if abs(self.measured - 1) > SETTINGS_ARE_FINE else 1.0

    def see(self, time_s: float, dashes: tuple[Dash, ...], pose: Pose) -> bool:
        """pose: where the driver thinks it is. Returns whether the share changed."""
        before, before_pose, wait_s = self._dashes, self._pose, time_s - self._time_s
        self._dashes, self._pose, self._time_s = dashes, pose, time_s
        guess_cm = float((pose.position() - before_pose.position()) @ pose.forward())
        if guess_cm < MIN_MOVE_CM or wait_s > MAX_WAIT_S:
            self._speeds.clear()
            return False
        self._speeds.append(guess_cm / wait_s)
        turned = abs(math.remainder(pose.heading - before_pose.heading, 2 * math.pi))
        self._bends.append(turned / guess_cm)
        steady = len(self._speeds) == STEADY_PICTURES and \
            max(self._speeds) - min(self._speeds) < STEADY * max(self._speeds)
        if not before or not steady or max(self._bends) > MAX_BEND:
            return False
        errors = []
        for old in before:
            expected = pose.to_local(before_pose.to_world(old.center[None]))[0]
            for new in dashes:
                off = expected - new.center
                along = float(off @ new.direction) * np.sign(new.direction[0] or 1.0)
                side = abs(float(off @ [-new.direction[1], new.direction[0]]))
                if abs(new.direction[0]) > STRAIGHT and abs(along) < NEAR_CM and side < SIDE_CM \
                        and abs(old.length_cm - new.length_cm) < SAME_LENGTH_CM:
                    errors.append(along)
        if not errors:
            return False
        self._guessed_cm += guess_cm
        self._seen_cm += guess_cm + float(np.median(errors))
        if self._guessed_cm < ENOUGH_CM:
            return False
        change = 1 + self._trust * (self._seen_cm / self._guessed_cm - 1)
        self._trust = max(LAST_TRUST, 0.8 * self._trust)
        self.measured = min(LIMITS[1], max(LIMITS[0], self.measured * change))
        self._guessed_cm = self._seen_cm = 0.0
        return True
