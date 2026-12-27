"""Shows saved drives in the page.

Browsers do not play the mp4v videos we save. So the page asks for the picture of each moment,
and this computer opens the video.
"""
from __future__ import annotations

import csv
import threading
from bisect import bisect_right
from pathlib import Path

import cv2

from src.web.video import encode

NEAR = 40  # pictures: reading on is faster than searching in the file


class Player:
    """Keeps the last video open, because opening and searching take time."""

    def __init__(self) -> None:
        self._lock = threading.Lock()  # one picture at a time
        self._video: Path | None = None
        self._capture: cv2.VideoCapture | None = None
        self._times_s: list[float] = []
        self._next = 0                 # number of the picture that the file gives next
        self._last: bytes | None = None

    def picture(self, video: Path, at_s: float) -> bytes | None:
        """The picture that was on the screen `at_s` seconds after the start, as a JPEG."""
        with self._lock:
            if video != self._video:
                self._open(video)
            if not self._times_s:
                return None
            index = max(0, bisect_right(self._times_s, at_s) - 1)
            if index != self._next - 1:
                self._last = self._read(index)
            return self._last

    def close(self) -> None:
        with self._lock:
            self._close()

    def _open(self, video: Path) -> None:
        self._close()
        self._video, self._capture = video, cv2.VideoCapture(str(video))
        count = int(self._capture.get(cv2.CAP_PROP_FRAME_COUNT))
        self._times_s = picture_times(video, count, self._capture.get(cv2.CAP_PROP_FPS))

    def _close(self) -> None:
        if self._capture is not None:
            self._capture.release()
        self._video = self._capture = self._last = None
        self._times_s, self._next = [], 0

    def _read(self, index: int) -> bytes | None:
        if not self._next <= index < self._next + NEAR:
            self._capture.set(cv2.CAP_PROP_POS_FRAMES, index)
            self._next = index
        while self._next < index:
            self._capture.grab()
            self._next += 1
        good, picture = self._capture.read()
        self._next += 1
        return encode(picture) if good else self._last


def picture_times(video: Path, count: int, fps: float) -> list[float]:
    """When each picture was taken. The video file has one fixed speed, but the camera does not,
    so the true times come from the table beside it."""
    table = video.with_name("commands.csv")
    if table.is_file():
        try:
            with open(table, newline="") as file:
                times = [float(row["time"]) for row in csv.DictReader(file)]
        except (KeyError, TypeError, ValueError):
            times = []
        if times and len(times) == count:
            return times
    return [index / fps for index in range(count)] if fps > 0 else []
