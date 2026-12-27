"""Reads the live video and always hands out the newest frame."""
from __future__ import annotations

import ctypes
import math
import os
import sys
import threading
import time
from collections.abc import Callable
from typing import Protocol

import cv2
import numpy as np

from src.car.link import LinkConfig

RETRY_S = 0.5
OPEN_TIMEOUT_MS, READ_TIMEOUT_MS = 5000, 2000
GAP_S = 0.1            # a frame that comes later than this after the last one was held up on the way
CATCH_UP_S = 0.02      # and newer ones are right behind it


class VideoLostError(TimeoutError):
    """No new frame arrived in time."""


class Capture(Protocol):
    def isOpened(self) -> bool: ...  # noqa: N802 (OpenCV naming)

    def read(self) -> tuple[bool, np.ndarray | None]: ...

    def get(self, what: int) -> float: ...

    def release(self) -> None: ...


def set_ffmpeg_option(name: str, value: str) -> None:
    """OpenCV takes some FFmpeg options only from the environment.

    On Windows its FFmpeg library reads the old C runtime's own copy of the environment,
    which os.environ does not change.
    """
    os.environ[name] = value
    if sys.platform == "win32":
        ctypes.cdll.msvcrt._putenv(f"{name}={value}".encode())


def open_car_video(config: LinkConfig) -> cv2.VideoCapture:
    """The newest picture as soon as possible, because every delay makes the car turn late.

    FFmpeg decodes with one thread for each processor core, and every thread holds one picture
    back: 0.04 s each, 0.3 s with 8 cores and 0.5 s with 12. One is quick enough for this video.
    It also waits for packets that come out of order. The car is one Wi-Fi hop away, so a missing
    packet is lost, not late.
    """
    set_ffmpeg_option("OPENCV_FFMPEG_CAPTURE_OPTIONS",
                      f"rtsp_transport;{config.video_transport}|fflags;nobuffer|flags;low_delay"
                      "|max_delay;0|reorder_queue_size;0")
    # Wi-Fi glitches flood the terminal with decoder messages. The program reports them itself.
    set_ffmpeg_option("OPENCV_FFMPEG_LOGLEVEL", "-8")
    set_ffmpeg_option("OPENCV_LOG_LEVEL", "ERROR")
    return cv2.VideoCapture(config.video_url, cv2.CAP_FFMPEG,
                            [cv2.CAP_PROP_N_THREADS, 1,
                             cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, OPEN_TIMEOUT_MS,
                             cv2.CAP_PROP_READ_TIMEOUT_MSEC, READ_TIMEOUT_MS])


class CameraStream:
    """A thread keeps reading, so old frames never pile up. Reconnects when video is lost.

    Frame times are time.monotonic() at arrival. The camera's own delay is not included.
    """

    def __init__(self, open_capture: Callable[[], Capture], fps: float, timeout_s: float) -> None:
        self._open, self._fps, self._timeout_s = open_capture, fps, timeout_s
        self._news = threading.Condition()
        self._latest: tuple[float, np.ndarray, int] | None = None
        self.camera_ms = 0     # the camera's own clock when it took the frame that was read last
        self._returned_s = -math.inf
        self._closing = threading.Event()
        self._thread = threading.Thread(target=self._pump, name="camera", daemon=True)
        self._thread.start()

    def __enter__(self) -> CameraStream:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def fps(self) -> float:
        return self._fps

    def read(self, timeout_s: float | None = None) -> tuple[float, np.ndarray]:
        """Wait for a frame that was not returned before. Raises VideoLostError.

        Wi-Fi holds frames up and then delivers them all together, the oldest first. In our recorded
        race the first one after a gap showed the car as it was 0.1 s before. A driver that takes it for
        new thinks that it left the road. So after a gap, wait a moment more and take the newest one.
        """
        with self._news:
            wait = self._timeout_s if timeout_s is None else timeout_s
            if not self._news.wait_for(lambda: self._latest is not None, wait):
                raise VideoLostError(f"no new frame for {wait:.1f} s")
            if self._latest[0] - self._returned_s > GAP_S:
                self._news.wait_for(self._closing.is_set, CATCH_UP_S)
            latest, self._latest = self._latest, None
            self._returned_s, frame, self.camera_ms = latest
            return self._returned_s, frame

    def close(self) -> None:
        self._closing.set()
        self._thread.join((OPEN_TIMEOUT_MS + READ_TIMEOUT_MS) / 1000)

    def _pump(self) -> None:
        while not self._closing.is_set():
            capture = self._open()
            try:
                while capture.isOpened() and not self._closing.is_set():
                    ok, frame = capture.read()
                    if not ok or frame is None:
                        break
                    camera_ms = round(capture.get(cv2.CAP_PROP_POS_MSEC))
                    with self._news:
                        self._latest = time.monotonic(), frame, camera_ms
                        self._news.notify_all()
            finally:
                capture.release()
            self._closing.wait(RETRY_S)
