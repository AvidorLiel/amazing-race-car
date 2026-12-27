"""Stopwatch from GO, and lap times.

The simulator knows how far the car went. The real car does not, so there a person presses
the lap button.
"""
from __future__ import annotations

import time
from collections.abc import Callable


class LapClock:
    def __init__(self, lap_cm: float | None, clock: Callable[[], float] = time.perf_counter) -> None:
        """lap_cm: length of one lap, or None to count laps only by mark()."""
        self._lap_cm, self._clock = lap_cm, clock
        self._start_s: float | None = None
        self._stop_s: float | None = None
        self._start_cm = 0.0
        self.laps_s: list[float] = []

    def start(self, progress_cm: float | None) -> None:
        self._start_s, self._stop_s = self._clock(), None
        self._start_cm = progress_cm or 0.0
        self.laps_s = []

    def update(self, progress_cm: float | None) -> None:
        if self._lap_cm is None or progress_cm is None or not self.running:
            return
        if progress_cm - self._start_cm >= self._lap_cm * (len(self.laps_s) + 1):
            self.mark()

    def mark(self) -> None:
        if self.running:
            self.laps_s.append(self.seconds() - sum(self.laps_s))

    def stop(self) -> None:
        if self.running:
            self._stop_s = self._clock()

    @property
    def running(self) -> bool:
        return self._start_s is not None and self._stop_s is None

    def seconds(self) -> float:
        if self._start_s is None:
            return 0.0
        return (self._clock() if self._stop_s is None else self._stop_s) - self._start_s
