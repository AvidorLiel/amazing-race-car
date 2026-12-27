"""The live driving loop: newest frame -> decide -> command -> show and save."""
from __future__ import annotations

import ctypes
import sys
import time
from collections.abc import Callable
from typing import Protocol

import cv2
import numpy as np

from src.car.broken_picture import is_broken
from src.car.camera_stream import CameraStream, VideoLostError
from src.car.link import CarLink
from src.control.keyboard import apply_key, english
from src.control.lane_driver import LaneDriver
from src.core.types import WHEEL_STRAIGHT
from src.perception.from_above import draw_from_above
from src.perception.overlay import draw_lane, draw_obstacles
from src.perception.road_overlay import draw_road
from src.recorder.run_recorder import RunRecorder, Telemetry

LATE_S = 0.08     # a picture comes every 0.04 s. After this, do not wait for it to send a command
CUT_S = 0.15      # a longer gap between pictures counts as a cut, in the summary
NO_KEY = -1
QUIT_KEYS = (ord("q"), 27)
STOP_KEY, GO_KEY = ord(" "), ord("g")
WHITE, RED = (255, 255, 255), (0, 0, 230)


class Window(Protocol):
    def show(self, image: np.ndarray) -> int:
        """Display the image and return the pressed key, or -1. Closing it counts as Q."""
        ...

    def key(self) -> int:
        """The same without a new image, while a picture is late."""
        ...


def end_short_waits_on_time() -> None:
    """Windows ends a wait only every 15.6 ms, so looking for a key for 1 ms took that long too, with every
    picture. Ask it for 1 ms steps, as games and video players do. It ends together with the program."""
    if sys.platform == "win32":
        ctypes.windll.winmm.timeBeginPeriod(1)


class LiveWindow:
    def __init__(self, title: str) -> None:
        self._title = title
        end_short_waits_on_time()
        cv2.namedWindow(title, cv2.WINDOW_AUTOSIZE)

    def show(self, image: np.ndarray) -> int:
        cv2.imshow(self._title, cv2.resize(image, (960, 540)))
        return self.key()

    def key(self) -> int:
        key = cv2.waitKeyEx(1)
        closed = cv2.getWindowProperty(self._title, cv2.WND_PROP_VISIBLE) < 1
        return ord("q") if closed else key


def drive(stream: CameraStream, link: CarLink, window: Window, recorder: RunRecorder,
          make_driver: Callable[[], LaneDriver] | None, video_timeout_s: float = 1.0,
          resume_s: float = 0.0) -> list[float]:
    """Drive until Q. With make_driver the camera drives after G, otherwise the keyboard does.

    SPACE always stops. When a picture is late or broken the driver goes on by memory. After
    video_timeout_s without pictures the car stops. Then G is needed, unless they are back within
    resume_s. After video_timeout_s with only broken pictures the car stands and waits for a good one.
    Returns the length in seconds of each time without a good picture while driving.
    """
    driver = make_driver() if make_driver else None
    armed = lost = resume = False
    cuts: list[float] = []
    came_s = seen_s = time.perf_counter()  # the last picture, and the last good one
    wheel, speed = WHEEL_STRAIGHT, 0.0
    picture = np.zeros((720, 1280, 3), np.uint8)

    def by_memory(now_s: float) -> tuple[float, float]:
        if now_s - seen_s < video_timeout_s:
            return driver.coast(now_s)
        driver.stand_still(now_s)
        return WHEEL_STRAIGHT, 0.0

    while True:
        key = NO_KEY
        try:
            time_s, frame = stream.read(LATE_S)
        except VideoLostError:
            frame, now_s = None, time.perf_counter()
            if now_s - came_s < video_timeout_s:
                if driver is not None and armed:
                    wheel, speed = by_memory(now_s)
                link.send(wheel, link.limit_speed(speed))
                key = english(window.key())
            else:
                link.stop()
                if not lost:
                    lost, resume = True, armed and resume_s > 0
                    armed, wheel, speed = False, WHEEL_STRAIGHT, 0.0
                    if driver is not None:
                        driver.stand_still(now_s)
                    picture = picture // 2
                    _write(picture, "NO VIDEO - stopped", RED)
                key = english(window.show(picture))
                if key not in (*QUIT_KEYS, STOP_KEY):
                    continue  # nothing else works without video

        if frame is not None:
            came_s, broken = time_s, is_broken(frame)
            if not broken:
                gap_s, seen_s = time_s - seen_s, time_s
                link.watch(time_s, frame)
                if (armed or resume) and gap_s > CUT_S:
                    cuts.append(gap_s)
                armed = armed or (resume and gap_s < video_timeout_s + resume_s)
                lost = resume = False
            if driver is not None:
                if not broken:
                    wheel, speed = driver.decide(time_s, frame)
                elif armed:
                    wheel, speed = by_memory(time_s)
                if not armed:
                    wheel, speed = WHEEL_STRAIGHT, 0.0
            speed = link.limit_speed(speed)
            link.send(wheel, speed)       # before the drawing: until then the car drives with the old command
            latency_ms = (time.perf_counter() - time_s) * 1000
            telemetry = Telemetry(mode="manual" if driver is None else "broken")
            shown = frame
            if driver is not None and not broken:
                telemetry = describe(driver, frame, armed)
                road = getattr(driver, "road", None)
                shown = draw_road(frame, road, driver.view(frame)) if road is not None else frame
                shown = draw_lane(shown, driver.estimate, driver.view(frame))
                if driver.obstacles:
                    draw_obstacles(shown, driver.obstacles, telemetry.behavior)
            picture = shown.copy()
            if driver is not None and not broken:
                draw_from_above(picture, frame, driver, wheel)
            hint = "" if armed or driver is None else "  |  G to go"
            if armed and hasattr(driver, "lap"):
                hint = "  |  track learned" if driver.lap.learned else "  |  learning the track"
            _write(picture, f"{telemetry.mode}  wheel {wheel:.0f}  speed {speed:.0f}  "
                            f"{latency_ms:.0f} ms{hint}", WHITE)
            if link.error:
                _write(picture, f"CANNOT REACH THE CAR: {link.error}", RED, line=2)
            recorder.add(time_s, frame, picture, wheel, speed,
                         Telemetry(**{**vars(telemetry), "latency_ms": latency_ms}))
            key = english(window.show(picture))

        if key in QUIT_KEYS:
            return cuts
        if key == STOP_KEY:
            armed, resume, wheel, speed = False, False, WHEEL_STRAIGHT, 0.0
            link.stop()
        elif driver is None:
            wheel, speed = apply_key(key, wheel, speed)
        elif key == GO_KEY and not armed:
            driver, armed = make_driver(), True


def describe(driver: LaneDriver, frame: np.ndarray, armed: bool) -> Telemetry:
    estimate, goal, obstacle = driver.estimate, driver.goal, driver.nearest_obstacle
    path = estimate.path if estimate.found else estimate.wall_path
    offset = -float(path[0][1]) if path is not None and len(path) else None
    goal_x, curvature = None, 0.0
    if goal is not None:
        x = driver.view(frame).to_frame(goal[None])[0][0]
        goal_x = float(2 * x / frame.shape[1] - 1)
        curvature = float(2 * goal[1] / (goal @ goal))
    return Telemetry(goal_x, offset, estimate.visible_cm, curvature, estimate.confidence,
                     mode=driver.mode if armed else "stop",
                     obstacle_kind=obstacle.kind if obstacle else "",
                     obstacle_conf=obstacle.confidence if obstacle else None,
                     behavior=driver.behavior if armed else "stop")


def _write(image: np.ndarray, text: str, color: tuple[int, int, int], line: int = 1) -> None:
    place = (20, 45 * line)
    scale = image.shape[1] / 1280
    cv2.putText(image, text, place, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 5, cv2.LINE_AA)
    cv2.putText(image, text, place, cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2, cv2.LINE_AA)
