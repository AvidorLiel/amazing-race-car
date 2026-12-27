"""The permission to move. GO gives it, and STOP, silence or lost video take it away.

Every speed command passes through SafeLink, which sends zero when there is no permission.
So STOP works at once, even if the driving loop is in the middle of a frame.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable

import numpy as np

from src.car.link import CarLink
from src.core.types import WHEEL_STRAIGHT

HEARTBEAT_S = 1.0  # the page that pressed GO must be heard from at least this often


class DrivePermit:
    def __init__(self, clock: Callable[[], float] = time.perf_counter) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._count = 0
        self._number = 0
        self._heard_s = 0.0
        self.pilot = ""          # the page that pressed GO
        self.reason = ""         # why the last permission ended

    def grant(self, page: str) -> int:
        with self._lock:
            self._count += 1
            self._number = self._count
            self._heard_s = self._clock()
            self.pilot, self.reason = page, ""
            return self._number

    def revoke(self, reason: str) -> None:
        with self._lock:
            self._end(reason)

    def beat(self, page: str) -> None:
        with self._lock:
            self._expire()  # first: a heartbeat that comes too late changes nothing
            if self._number and page == self.pilot:
                self._heard_s = self._clock()

    def number(self) -> int:
        """A different number for every GO, or 0 if the car may not move."""
        with self._lock:
            self._expire()
            return self._number

    def _expire(self) -> None:
        if self._clock() - self._heard_s > HEARTBEAT_S:
            self._end("no_contact")

    def _end(self, reason: str) -> None:
        if self._number:
            self._number, self.reason = 0, reason


class SafeLink:
    """A CarLink that sends speed only with permission, and never above the slider."""

    def __init__(self, link: CarLink, permit: DrivePermit, limit_pct: float) -> None:
        self._link, self._permit = link, permit
        self._lock = threading.Lock()
        self.limit_pct = limit_pct
        self.last = (WHEEL_STRAIGHT, 0.0)

    @property
    def error(self) -> str | None:
        return self._link.error

    def limit_speed(self, speed_pct: float) -> float:
        if not self._permit.number():
            return 0.0
        return max(-self.limit_pct, min(self.limit_pct, self._link.limit_speed(speed_pct)))

    def send(self, wheel_pct: float, speed_pct: float) -> None:
        with self._lock:  # so nothing can slip in after the zero that stop() sends
            speed = self.limit_speed(speed_pct)
            self._link.send(wheel_pct, speed)
            self.last = wheel_pct, speed

    def watch(self, time_s: float, frame: np.ndarray) -> None:
        self._link.watch(time_s, frame)

    def stop(self) -> None:
        with self._lock:
            self._link.go_silent(False)  # the check tool may be silent on purpose right now
            self._link.stop()
            self.last = WHEEL_STRAIGHT, 0.0

    def go_silent(self, silent: bool) -> None:
        with self._lock:
            self._link.go_silent(silent and self._permit.number() != 0)
