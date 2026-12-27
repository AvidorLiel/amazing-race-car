"""Turns the newest picture into JPEG for the page, away from the driving loop.

The loop only leaves its newest snapshot here. One thread encodes it, and every viewer takes
the newest JPEG when it is ready for one, so a slow phone misses pictures but delays nobody.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import cv2
import numpy as np

from src.core.road import Road
from src.perception.bev import BirdsEyeView

VIEWS = ("overlay", "raw", "road", "board")
WIDTH_PX, BOARD_WIDTH_PX, QUALITY, MAX_FPS = 640, 900, 70, 15
WATCHED_S = 2.0  # a view that nobody asked for this long is not encoded
GREEN, YELLOW, WHITE = (90, 200, 60), (0, 255, 255), (255, 255, 255)


@dataclass(frozen=True)
class Snapshot:
    picture: np.ndarray                       # what the driving loop drew
    frame: np.ndarray                         # what the camera saw
    view: BirdsEyeView | None = None
    road: Road | None = None
    path: np.ndarray | None = None            # center line from the dashes, in cm


class VideoFeed:
    def __init__(self) -> None:
        self._news = threading.Condition()
        self._snapshot: Snapshot | None = None
        self._number = 0
        self._jpegs: dict[str, tuple[int, bytes]] = {}
        self._asked_s: dict[str, float] = {}
        self._closed = False
        self.board: Callable[[], np.ndarray] | None = None  # draws the simulated board
        self._thread = threading.Thread(target=self._encode_all, name="jpeg", daemon=True)
        self._thread.start()

    @property
    def live(self) -> bool:
        return self._snapshot is not None

    def publish(self, snapshot: Snapshot | None) -> None:
        """None means there is no car connected any more."""
        with self._news:
            self._snapshot = snapshot
            self._number += 1
            if snapshot is None:
                self._jpegs = {}
            self._news.notify_all()

    def next_jpeg(self, view: str, after: int, timeout_s: float) -> tuple[int, bytes] | None:
        """The newest picture later than number `after`, or None if none came in time."""
        with self._news:
            self._asked_s[view] = time.perf_counter()
            self._news.notify_all()
            ready = self._news.wait_for(
                lambda: self._closed or self._jpegs.get(view, (0,))[0] > after, timeout_s)
            return self._jpegs.get(view) if ready and not self._closed else None

    def close(self) -> None:
        with self._news:
            self._closed = True
            self._news.notify_all()
        self._thread.join()

    def _encode_all(self) -> None:
        while True:
            with self._news:
                self._news.wait_for(lambda: self._closed or self._waiting())
                if self._closed:
                    return
                number, snapshot, views = self._number, self._snapshot, self._waiting()
                board = self.board
            start_s = time.perf_counter()
            jpegs = {view: (number, to_jpeg(snapshot, view, board)) for view in views}
            with self._news:
                if self._snapshot is not None:
                    self._jpegs.update(jpegs)
                self._news.notify_all()
            time.sleep(max(0.0, start_s + 1 / MAX_FPS - time.perf_counter()))

    def _waiting(self) -> list[str]:
        """Views that somebody watches and that have a newer picture to encode."""
        if self._snapshot is None:
            return []
        now = time.perf_counter()
        return [view for view, asked_s in self._asked_s.items() if now - asked_s < WATCHED_S
                and self._jpegs.get(view, (0,))[0] < self._number]


def to_jpeg(snapshot: Snapshot, view: str,
            board: Callable[[], np.ndarray] | None = None) -> bytes:
    try:
        image = board() if view == "board" and board else draw(snapshot, view)
    except Exception:  # noqa: BLE001 - a drawing problem must not cost us the video
        image = snapshot.picture
    return encode(image, BOARD_WIDTH_PX if view == "board" else WIDTH_PX)


def encode(image: np.ndarray, width_px: int = WIDTH_PX) -> bytes:
    if image.shape[1] > width_px:
        height = round(image.shape[0] * width_px / image.shape[1])
        image = cv2.resize(image, (width_px, height), interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, QUALITY])[1].tobytes()


def draw(snapshot: Snapshot, view: str) -> np.ndarray:
    if view == "raw":
        return snapshot.frame
    if view == "road" and snapshot.view is not None:
        return draw_from_above(snapshot)
    return snapshot.picture  # the driving loop already drew the road on it


def draw_from_above(snapshot: Snapshot) -> np.ndarray:
    """The floor ahead seen from above: green is road, yellow its middle, white its edges."""
    view, road = snapshot.view, snapshot.road
    flat = view.warp(snapshot.frame)
    flat[~view.visible] = 40
    lines = [(snapshot.path, YELLOW)]
    if road is not None:
        if road.mask.shape == flat.shape[:2]:
            region = road.mask.astype(bool)
            flat[region] = (0.6 * flat[region] + 0.4 * np.array(GREEN)).astype(np.uint8)
        lines = [(road.left, WHITE), (road.right, WHITE), (road.center, YELLOW)]
    for points, color in lines:
        if points is not None and len(points) >= 2:
            pixels = np.round(view.to_pixels(points)).astype(np.int32)
            cv2.polylines(flat, [pixels], False, color, 3, cv2.LINE_AA)
    return flat
