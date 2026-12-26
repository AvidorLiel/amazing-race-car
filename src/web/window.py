"""The web page seen from the driving loop.

drive() in src/car/session.py talks to a window and to a recorder. WebWindow plays both, so
the loop and its safety stops are the same ones the desktop window uses.
"""
from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from src.car.session import GO_KEY, QUIT_KEYS, STOP_KEY
from src.control.lane_driver import LaneDriver
from src.core.types import WHEEL_STRAIGHT
from src.recorder.run_recorder import RunRecorder, Telemetry
from src.web.laps import LapClock
from src.web.permit import DrivePermit
from src.web.video import Snapshot, VideoFeed

NO_KEY = -1
PLAN_POINTS = 40


@dataclass(frozen=True)
class Seen:
    """What the loop did with its last frame."""

    frame: np.ndarray
    wheel: float
    speed: float
    telemetry: Telemetry


class WebWindow:
    def __init__(self, permit: DrivePermit, feed: VideoFeed, laps: LapClock,
                 make_driver: Callable[[], LaneDriver], start_run: Callable[[], RunRecorder],
                 progress_cm: Callable[[], float] | None) -> None:
        self._permit, self._feed, self._laps = permit, feed, laps
        self._build, self._start_run, self._progress_cm = make_driver, start_run, progress_cm
        self._driver: LaneDriver | None = None
        self._news: Seen | None = None
        self._driving = 0  # number of the permission the loop is driving with
        self._savers: list[threading.Thread] = []
        self.recorder: RunRecorder | None = None
        self.unfinished: set[str] = set()  # names of runs that are still being written
        self.leave = threading.Event()   # set: the loop ends at the next frame
        self.started = False
        self.video = False
        self.status: dict = {}
        self.save_error = ""

    def make_driver(self) -> LaneDriver:
        self._driver = self._build()
        return self._driver

    def add(self, time_s: float, frame: np.ndarray, picture: np.ndarray, wheel: float,
            speed: float, telemetry: Telemetry) -> None:
        """The loop saves a frame here, just before it shows it."""
        self._news = Seen(frame, wheel, speed, telemetry)
        if self.recorder is not None:
            self.recorder.add(time_s, frame, picture, wheel, speed, telemetry)

    def show(self, image: np.ndarray) -> int:
        seen, self._news = self._news, None
        self.started = True
        self.video = seen is not None  # without video, the loop shows but saves nothing
        if seen is None:
            self._permit.revoke("video_lost")
            self._feed.publish(Snapshot(image, image))
            self.status = {}
        else:
            driver = self._driver
            self._feed.publish(Snapshot(image, seen.frame, driver.view(seen.frame),
                                        getattr(driver, "road", None), driver.estimate.path))
            self.status = describe(driver, seen)
        if self._driving and self._progress_cm:
            self._laps.update(self._progress_cm())
        return self._next_key()

    def key(self) -> int:
        """While a picture is late. STOP itself does not wait for this: SafeLink sends it."""
        return self._next_key()

    def finish(self) -> None:
        """Close the open recording, and wait until everything is on the disk."""
        self._end_drive()
        for saver in self._savers:
            saver.join()

    def _next_key(self) -> int:
        number = self._permit.number()
        if self._driving and number != self._driving:
            self._end_drive()
            return QUIT_KEYS[0] if self.leave.is_set() else STOP_KEY
        if self.leave.is_set():
            return QUIT_KEYS[0]
        if number and not self._driving:
            self._driving = number
            self._laps.start(self._progress_cm() if self._progress_cm else None)
            try:
                self.recorder, self.save_error = self._start_run(), ""
                self.unfinished.add(self.recorder.folder.name)
            except OSError as problem:  # driving matters more than saving
                self.save_error = str(problem)
            return GO_KEY
        return NO_KEY

    def _end_drive(self) -> None:
        self._driving = 0
        self._laps.stop()
        recorder, self.recorder = self.recorder, None
        if recorder is not None:  # writing the last frames takes time, so not in the loop
            saver = threading.Thread(target=self._save, args=(recorder,), name="save-run")
            saver.start()
            self._savers.append(saver)

    def _save(self, recorder: RunRecorder) -> None:
        recorder.close()
        self.save_error = recorder.error or ""
        self.unfinished.discard(recorder.folder.name)


def describe(driver: LaneDriver, seen: Seen) -> dict:
    """The numbers for the gauges, ready for JSON."""
    road, plan = getattr(driver, "road", None), getattr(driver, "plan", None)
    telemetry = seen.telemetry
    status = {"wheel": seen.wheel, "speed": seen.speed, "mode": telemetry.mode,
              "latency_ms": telemetry.latency_ms, "confidence": telemetry.confidence,
              "road": None, "plan": None}
    if road is not None:
        status["road"] = {"visible": bool(road.found), "confidence": float(road.confidence)}
    if plan is not None:
        count = min(len(plan.time_s), len(plan.speed_cm_s))
        pick = np.unique(np.linspace(0, count - 1, min(count, PLAN_POINTS)).astype(int))
        status["plan"] = {"action": plan.action, "target_pct": float(plan.target_pct),
                          "time_s": numbers(plan.time_s, pick),
                          "speed_cm_s": numbers(plan.speed_cm_s, pick)}
    return status


def numbers(values: np.ndarray, pick: np.ndarray) -> list[float]:
    if len(pick) == 0:
        return []
    return [round(float(v), 3) for v in np.nan_to_num(np.asarray(values)[pick], posinf=99.0)]


STILL = {"wheel": WHEEL_STRAIGHT, "speed": 0.0, "mode": "stop", "latency_ms": None,
         "confidence": 0.0, "road": None, "plan": None}
