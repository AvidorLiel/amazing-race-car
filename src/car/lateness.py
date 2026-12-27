"""How late did a picture come? The video carries the camera's own clock, so it can tell.

The camera's clock and ours started at different moments, so only the change counts: the picture that
was the quickest on its way, in the last seconds, was not held up. The others are compared to it.
"""
from __future__ import annotations

from collections import deque

REMEMBER_S = 20.0
ENOUGH_S = 5.0        # of video before the answer is used
SAME_CLOCK_S = 0.03   # a clock that moves away from ours by more than this in that time is not a clock
MOST_S = 0.5
NEW_CLOCK_S = 2.0     # no picture waits that long: the video started again, and its clock too


class Lateness:
    def __init__(self) -> None:
        self._ways: deque[tuple[float, float]] = deque()  # when each one came, and that minus its own time

    def of(self, came_s: float, taken_s: float) -> float:
        """Give it every picture: when it came by our clock, and when it was taken by the camera's.
        Returns by how many seconds it is later than usual. 0 if the camera does not tell the time."""
        way_s = came_s - taken_s
        if self._ways and abs(way_s - self._ways[-1][1]) > NEW_CLOCK_S:
            self._ways.clear()
        self._ways.append((came_s, way_s))
        while came_s - self._ways[0][0] > REMEMBER_S:
            self._ways.popleft()
        first_s = self._ways[0][0]
        if came_s - first_s < ENOUGH_S:
            return 0.0
        middle_s = (first_s + came_s) / 2
        before = min(way for time_s, way in self._ways if time_s <= middle_s)
        after = min(way for time_s, way in self._ways if time_s > middle_s)
        if abs(after - before) > SAME_CLOCK_S:
            return 0.0
        return min(MOST_S, way_s - min(before, after))
