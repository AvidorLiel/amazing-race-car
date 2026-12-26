"""Learns the track while driving the first lap, and uses it from the second lap on.

It is a list, not a map: how sharply the road bends at each centimeter driven. When the last
stretch bends just like one from a whole turn earlier, a lap was closed. From then on, the road
ahead is what was seen one lap ago. So it keeps learning, and always remembers the last lap.

Only what the camera saw and the driver's own guess of the distance are used. That guess is not
exact, so the place on the lap is matched again with every picture.
"""
from __future__ import annotations

import math

import numpy as np

from src.planning.speed_profile import curvature, smooth_path

LONGEST_CM = 30000                # of driving that is remembered, about 100 laps
START = 300                       # room for a little backing up at the start
MATCH_BEHIND, MATCH_AHEAD = 90, 12  # the stretch that is compared, around the car
SHORTEST_LAP_CM = 120
MAX_TURN_ERROR = math.radians(40)   # a closed track turns the car once around: 360 degrees
SAME_BEND = 0.035                 # typical difference in 1 / bend radius (1/cm) of the same road
MIN_BEND = 0.03                   # a straight stretch looks like any other straight one
SEARCH_CM = 10                    # how far the guess of the place may be wrong
PULL = 0.00002                    # how much a small correction is preferred to a big one
FORGET_AFTER = 25                 # pictures, one second
FIT_CM = 1.0                      # how well the learned road must lie on the road seen now
END_CM = 4                        # smoothing makes both ends of the seen road look too straight
MIN_FIT = 8                       # centimeters of road needed for that


class LapMemory:
    def __init__(self) -> None:
        self._sum = np.zeros(LONGEST_CM)
        self._weight = np.zeros(LONGEST_CM)
        self._at_cm = float(START)
        self._lost = 0                   # pictures in a row that do not look like the last lap
        self.lap_cm: int | None = None   # None until the first lap is closed

    @property
    def learned(self) -> bool:
        return self.lap_cm is not None

    def move(self, cm: float) -> None:
        """The car moved this far along the road. Backward is negative."""
        self._at_cm = min(max(self._at_cm + cm, 1.0), LONGEST_CM - 100.0)

    def see(self, road: np.ndarray, confidence: float) -> None:
        """road: the middle of the road seen now, (forward, right) from the car in cm."""
        road = smooth_path(road, 4.0)
        first = self._first_cell(road)
        bends = curvature(road)[END_CM:-END_CM]
        cells = np.arange(first + END_CM, first + END_CM + len(bends))
        weights = confidence * np.linspace(1.0, 0.3, len(bends))  # near is seen better
        self._sum[cells] += weights * bends
        self._weight[cells] += weights
        self._find_place()

    def ahead(self, road: np.ndarray, length_cm: float) -> np.ndarray:
        """The learned road after the end of the road seen now, in the same coordinates."""
        nothing = np.empty((0, 2))
        if self.lap_cm is None:
            return nothing
        road = smooth_path(road, 4.0)
        first, count = self._first_cell(road), len(road)
        cells = np.arange(first, first + count + round(length_cm)) - self.lap_cm
        known = self._weight[cells] > 0
        if not known[:count].all() or count < MIN_FIT:
            return nothing
        if not known.all():
            cells = cells[:int(known.argmin())]
        learned = _draw(self._bends(cells))
        learned, error_cm = _lay_on(learned, road)
        if error_cm > FIT_CM:
            return nothing
        return learned[count:] + (road[-1] - learned[count - 1])

    def _first_cell(self, road: np.ndarray) -> int:
        return round(self._at_cm + float(np.linalg.norm(road[0])))

    def _bends(self, cells: np.ndarray) -> np.ndarray:
        """Averaged over 7 cm: drawn lines are never exactly the same twice."""
        near = cells[:, None] + np.arange(-3, 4)
        weight = self._weight[near].sum(1)
        return self._sum[near].sum(1) / np.maximum(weight, 1e-9)

    def _find_place(self) -> None:
        """Which earlier stretch looks like this one?"""
        here = round(self._at_cm)
        now = np.arange(here - MATCH_BEHIND, here + MATCH_AHEAD)
        now = now[now >= START]
        now = now[self._weight[now] > 0]
        if len(now) < 0.7 * (MATCH_BEHIND + MATCH_AHEAD):
            return
        bends = self._bends(now)
        if self.lap_cm is None:
            if bends.std() < MIN_BEND:
                return
            laps = np.arange(SHORTEST_LAP_CM, now[0] - START)
            around = np.concatenate([[0], np.cumsum(self._bends(np.arange(START, here)))])
            turned = np.abs(around[here - START] - around[here - START - laps])
            laps = laps[np.abs(turned - 2 * math.pi) < MAX_TURN_ERROR]
            pull = 0.0
        else:
            laps = self.lap_cm + np.arange(-SEARCH_CM, SEARCH_CM + 1)
            laps = laps[laps < now[0] - START]
            pull = PULL
        if not len(laps):
            return
        before = now[None] - laps[:, None]
        covered = (self._weight[before] > 0).mean(1) > 0.8
        error = np.square(self._bends(before.ravel()).reshape(before.shape) - bends).mean(1)
        error = np.where(covered, error, np.inf)
        if self.lap_cm is not None:
            error = error + pull * np.square(laps - self.lap_cm)
        best = int(error.argmin())
        if error[best] < SAME_BEND ** 2:
            self.lap_cm, self._lost = int(laps[best]), 0
        elif np.isfinite(error[best]):
            self._lost += 1
            if self._lost >= FORGET_AFTER:   # learn it again rather than believe a wrong place
                self.lap_cm = None


def _draw(bends: np.ndarray) -> np.ndarray:
    """A path with these bends, one point every centimeter."""
    heading = np.concatenate([[0], np.cumsum((bends[1:] + bends[:-1]) / 2)])
    middle = (heading[1:] + heading[:-1]) / 2
    steps = np.column_stack([np.cos(middle), np.sin(middle)])
    return np.vstack([np.zeros(2), np.cumsum(steps, axis=0)])


def _lay_on(path: np.ndarray, seen: np.ndarray) -> tuple[np.ndarray, float]:
    """Move and turn the path so that its first part lies on the seen road."""
    start = path[:len(seen)]
    a, b = start - start.mean(0), seen - seen.mean(0)
    turn = math.atan2((a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum(), (a * b).sum())
    cos, sin = math.cos(turn), math.sin(turn)
    moved = (path - start.mean(0)) @ np.array([[cos, sin], [-sin, cos]]) + seen.mean(0)
    return moved, float(np.linalg.norm(moved[:len(seen)] - seen, axis=1).max())
