"""Runs the tools of tools/car.py with the web page asking the questions."""
from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from statistics import median

import numpy as np

from src.car.camera_stream import CameraStream, VideoLostError
from src.car.link import LinkConfig
from src.web import hebrew
from src.web.permit import DrivePermit, SafeLink
from src.web.video import Snapshot, VideoFeed
from tools.car import MOTOR_TOP_BYTE, check, find_motor_start, measure_latency

TOOLS = ("check", "motor", "latency")
SLICE_S = 0.1


class ToolStopped(Exception):
    """STOP was pressed, or the page was closed."""


class ToolStream:
    """Hands the tool the camera pictures, shows them on the page, and ends the tool on STOP."""

    def __init__(self, stream: CameraStream, permit: DrivePermit, feed: VideoFeed) -> None:
        self._stream, self._permit, self._feed = stream, permit, feed

    def read(self, timeout_s: float = 2.0) -> tuple[float, np.ndarray]:
        for _ in range(max(1, round(timeout_s / SLICE_S))):
            if not self._permit.number():
                raise ToolStopped
            try:
                time_s, frame = self._stream.read(SLICE_S)
            except VideoLostError:
                continue
            self._feed.publish(Snapshot(frame, frame))
            return time_s, frame
        raise VideoLostError(f"no new frame for {timeout_s:.1f} s")


class Questions:
    """Shows one question at a time and waits for its button. The video keeps moving."""

    def __init__(self, stream: ToolStream) -> None:
        self._stream = stream
        self._lock = threading.Lock()
        self._count = 0
        self._answer: str | None = None
        self.current: dict | None = None

    def ask(self, question: str) -> str:
        with self._lock:
            self._count += 1
            self._answer = None
            self.current = {"id": self._count, "text": hebrew.translate(question),
                            "buttons": hebrew.buttons(question)}
        while self._answer is None:
            try:
                self._stream.read(SLICE_S)
            except VideoLostError:
                pass
        return self._answer

    def answer(self, question_id: int, answer: str) -> bool:
        with self._lock:
            question = self.current
            if question is None or question["id"] != question_id \
                    or answer not in [b["answer"] for b in question["buttons"]]:
                return False
            self.current, self._answer = None, answer
            return True


def link_settings(name: str, config: LinkConfig, limit_pct: float) -> tuple[LinkConfig, float]:
    """The motor test looks for the power that moves the car, so it needs a wider range."""
    if name == "motor":
        return replace(config, full_speed_byte=MOTOR_TOP_BYTE, max_speed_pct=100.0), 100.0
    return config, limit_pct if name == "latency" else config.max_speed_pct


def run_tool(name: str, link: SafeLink, stream: ToolStream, ask: Callable[[str], str],
             picture: Path) -> list[str]:
    """The result, in Hebrew. Suggested values are only shown, never written to a file."""
    if name == "check":
        lines = check(link, stream, ask, picture) or ["Everything works"]
    elif name == "motor":
        lines = [find_motor_start(link, stream, ask)]
    else:
        delays = measure_latency(link, stream, link.limit_pct)
        lines = ["The picture hardly moved"]
        if len(delays) >= 3:
            lines = ["Delays (ms): " + ", ".join(f"{d * 1000:.0f}" for d in delays),
                     f"Set command_latency_s: {median(delays):.2f}"]
    return [hebrew.translate(line) for line in dict.fromkeys(lines)]
