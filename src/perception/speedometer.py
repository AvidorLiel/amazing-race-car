"""Measures how fast the car really drives, from its pictures.

The same command drives a car almost twice as fast with a full battery as with a tired one. A driver that does
not know it turns too late. The lines on the sheet do not move, so they tell: the lines of this picture, moved
by what the car drove, must lie on the lines of the picture before. We try every distance that is possible and
keep the one that fits best. Then we compare the last lap with the driver's own guess of its motion.

Backward it is not worth learning a speed: the car backs up for about a second, and every time at another
speed. So there we only correct where it is, after every picture.
"""
from __future__ import annotations

import math
from collections import deque
from collections.abc import Callable

import cv2
import numpy as np

from src.core.types import Pose
from src.perception.bev import FAR_CM, HALF_WIDTH_CM, PX_PER_CM

SHRINK = 2                                 # half the resolution is exact enough, and quick
POINTS = 150                               # of the lines are compared
MIN_POINTS = 60
DRIVEN_CM = np.arange(-1.0, 7.6, 0.5)      # what a car can drive between two pictures
MOST_BACK_CM_S = 20.0                      # our car never backed up faster than this
TURNED = np.radians([-6, -3, 0, 3, 6])     # more or less than the driver thinks
FINER = ((0.2, 1.0), (0.1, 0.4))           # then smaller steps around the best one: cm, degrees
ANY_CM = np.arange(-0.5, 8.0, 0.5)         # the same without a guess of the driver
ANY_TURN = np.radians(np.arange(-14, 14.1, 2))
FAR_OFF_CM = 0.8                           # a point further than this from every line is just wrong
FITS_CM = 0.25                             # the mean distance of the points when the answer is good
CLEARLY_CM = 0.06                          # an answer must fit that much better than
OTHER_ANSWER_CM = 1.2                      # any other one further than this from it
OTHER_TURN = math.radians(5)
SURPRISE = 0.01                            # dashes look alike, so prefer a little what is expected
MAX_WAIT_S = 0.2                           # between two pictures
TOO_SHORT_CM = 0.05                        # the car stands, or almost
STANDS_CM = 0.25                           # less than this is a car that did not start yet
LAST_CM = 300.0                            # of driving are compared, about a lap
FIRST_CM = 15.0                            # that many are taken as if the settings were right
SETTINGS_ARE_FINE = 0.05                   # a smaller difference is within the error
LIMITS = (0.5, 1.6)                        # a car is not further off its settings than this


class Speedometer:
    def __init__(self) -> None:
        self.measured = 1.0                # real speed divided by the speed in the settings
        self._driven: deque[tuple[float, float]] = deque()  # cm by the settings, and cm seen
        self._before: np.ndarray | None = None
        self._pose, self._time_s = Pose(0, 0, 0), -math.inf

    @property
    def share(self) -> float:
        """The same, to use: 1 unless the difference is clear."""
        return self.measured if abs(self.measured - 1) > SETTINGS_ARE_FINE else 1.0

    def see(self, time_s: float, lines: np.ndarray, floor: np.ndarray, pose: Pose) -> Pose:
        """lines: where ink was seen on the floor. floor: which part of it the camera shows.
        pose: where the driver thinks it is. Returns where it is."""
        before, before_pose, wait_s = self._before, self._pose, time_s - self._time_s
        lines, floor = lines[::SHRINK, ::SHRINK] > 0, floor[::SHRINK, ::SHRINK]
        self._before, self._pose, self._time_s = distances(lines, floor), pose, time_s
        guess_cm = float((pose.position() - before_pose.position()) @ before_pose.forward())
        if before is None or wait_s > MAX_WAIT_S or abs(guess_cm) < TOO_SHORT_CM:
            return pose
        turned = math.remainder(pose.heading - before_pose.heading, 2 * math.pi)
        possible = DRIVEN_CM if guess_cm > 0 else -np.arange(-0.5, MOST_BACK_CM_S * wait_s + 0.5, 0.25)
        seen_cm = motion_between(before, lines & floor, guess_cm, turned, possible)
        if guess_cm < 0:
            if seen_cm is not None:
                self._pose = _along(before_pose, seen_cm, turned * seen_cm / guess_cm)
            return self._pose
        if seen_cm is None or seen_cm < STANDS_CM:
            return pose
        self._driven.append((guess_cm / self.share, seen_cm))
        while sum(settings for settings, _ in self._driven) > LAST_CM:
            self._driven.popleft()
        by_settings, seen = np.sum(self._driven, axis=0) + FIRST_CM
        self.measured = min(LIMITS[1], max(LIMITS[0], float(seen / by_settings)))
        return pose


def _along(start: Pose, driven_cm: float, turned: float) -> Pose:
    middle = start.heading + turned / 2
    return Pose(start.x + driven_cm * math.cos(middle), start.y + driven_cm * math.sin(middle),
                start.heading + turned)


def distances(lines: np.ndarray, floor: np.ndarray) -> np.ndarray:
    """For every place on the floor: cm to the nearest line. Not a number where nothing is seen."""
    away = cv2.distanceTransform((~(lines & floor)).astype(np.uint8), cv2.DIST_L2, 3)
    away = np.minimum(away, FAR_OFF_CM * PX_PER_CM / SHRINK) * SHRINK / PX_PER_CM
    away[~floor] = np.nan
    return away


def motion_between(before: np.ndarray, lines: np.ndarray, guess_cm: float, turned: float,
                   possible: np.ndarray = DRIVEN_CM) -> float | None:
    """How many cm the car drove between two pictures. None if nothing fits.

    before: distances() of the picture before. lines: the ones of this picture.
    guess_cm, turned: what the driver thinks. The turn is in radians. possible: the cm to try.
    """
    if (points := _some_of(lines, POINTS)) is None:
        return None

    def misfit(driven: np.ndarray, turn: np.ndarray) -> np.ndarray:
        return _misfit(before, points, driven, turn) + SURPRISE * np.abs(driven - guess_cm)

    driven, turn = _every_pair(possible, turned + TURNED)
    fits = misfit(driven, turn)
    best = fits.argmin()
    others = fits[np.abs(driven - driven[best]) > OTHER_ANSWER_CM]
    if others.min(initial=math.inf) < fits[best] + CLEARLY_CM:
        return None                # only lines along the road are in view: they look the same everywhere
    cm, _, fit = _finer(misfit, driven[best], turn[best])
    return cm if fit < FITS_CM else None


def arc_between(before: np.ndarray, lines: np.ndarray) -> tuple[float, float]:
    """How far the car drove between two pictures and how much it turned, in cm and radians, without any
    guess. Slower than motion_between. Not a number: not clear. On a straight only the turn is clear."""
    if (points := _some_of(lines, 2 * POINTS)) is None:
        return math.nan, math.nan

    def misfit(driven: np.ndarray, turn: np.ndarray) -> np.ndarray:
        return _misfit(before, points, driven, turn)

    driven, turn = _every_pair(ANY_CM, ANY_TURN)
    fits = misfit(driven, turn)
    best = fits.argmin()
    clear = [fits[np.abs(tried - tried[best]) > far].min() > fits[best] + CLEARLY_CM
             for tried, far in ((driven, OTHER_ANSWER_CM), (turn, OTHER_TURN))]
    cm, turned, fit = _finer(misfit, driven[best], turn[best])
    if fit > FITS_CM:
        return math.nan, math.nan
    return cm if clear[0] else math.nan, turned if clear[1] else math.nan


def _some_of(lines: np.ndarray, count: int) -> tuple[np.ndarray, np.ndarray] | None:
    """Places on the lines, evenly picked: cm ahead and cm to the right."""
    rows, columns = np.nonzero(lines)
    if len(rows) < MIN_POINTS:
        return None
    pick = np.linspace(0, len(rows) - 1, min(count, len(rows))).astype(int)
    return (FAR_CM - rows[pick] * SHRINK / PX_PER_CM,
            columns[pick] * SHRINK / PX_PER_CM - HALF_WIDTH_CM)


def _misfit(before: np.ndarray, points: tuple[np.ndarray, np.ndarray], driven: np.ndarray,
            turn: np.ndarray) -> np.ndarray:
    """The mean distance from the lines before, for each way to drive. A car drives an arc."""
    ahead, right = points
    cos, sin = np.cos(turn)[:, None], np.sin(turn)[:, None]
    x = (driven * np.cos(turn / 2))[:, None] + ahead * cos - right * sin
    y = (driven * np.sin(turn / 2))[:, None] + ahead * sin + right * cos
    row = np.rint((FAR_CM - x) * PX_PER_CM / SHRINK).astype(int)
    column = np.rint((y + HALF_WIDTH_CM) * PX_PER_CM / SHRINK).astype(int)
    inside = (row >= 0) & (row < before.shape[0]) & (column >= 0) & (column < before.shape[1])
    away = np.where(inside, before[np.where(inside, row, 0), np.where(inside, column, 0)], np.nan)
    known = np.isfinite(away)
    mean = np.where(known, away, 0).sum(1) / np.maximum(known.sum(1), 1)
    return np.where(known.sum(1) > len(ahead) / 2, mean, FAR_OFF_CM)


def _finer(misfit: Callable[[np.ndarray, np.ndarray], np.ndarray], cm: float,
           turn: float) -> tuple[float, float, float]:
    """The best answer near this one, and how well it fits."""
    for step_cm, step_deg in FINER:
        steps = np.arange(-2, 3)
        driven, turns = _every_pair(cm + step_cm * steps, turn + math.radians(step_deg) * steps)
        fits = misfit(driven, turns)
        best = fits.argmin()
        cm, turn = driven[best], turns[best]
    return float(cm), float(turn), float(fits[best])


def _every_pair(first: np.ndarray, second: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return np.repeat(first, len(second)), np.tile(second, len(first))
