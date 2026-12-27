"""One connection to a car, controlled from the web page. The page's buttons call this."""
from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from src.car.camera_stream import CameraStream, Capture, VideoLostError, open_car_video
from src.car.link import CarLink, LinkConfig, load_link_config, only_program
from src.car.session import drive
from src.control.lane_driver import LaneDriver
from src.core.config import SimConfig, as_real_car, load_config
from src.recorder.run_recorder import RunRecorder, new_run_folder
from src.sim.track import load_track
from src.web.board import Board
from src.web.drivers import DRIVER_CONFIG, MODES, RACE_CONFIG, HeldButtons, build_driver
from src.web.guided import TOOLS, Questions, ToolStopped, ToolStream, link_settings, run_tool
from src.web.laps import LapClock
from src.web.permit import DrivePermit, SafeLink
from src.web.player import Player
from src.web.runs import find_run_file, list_runs
from src.web.video import VideoFeed
from src.web.window import STILL, WebWindow
from tools.car import FIRST_FRAME_S, LINK_CONFIG, SIM_CONFIG, make_fake

SOURCES = ("sim", "car")
TRACKS = ("white_1", "pink_1", "pink_2")  # boards of the simulator. The first one is the default
RACES = Path("docs/races")                # the best races, saved in the repository
START_LIMIT_PCT = 30.0


class Refused(Exception):
    """The page asked for something that is not possible now. The text is a code for the page."""


@dataclass(frozen=True)
class Rig:
    """A car to connect to."""

    config: LinkConfig
    sim: SimConfig
    open_capture: Callable[[], Capture]
    progress_cm: Callable[[], float] | None = None  # only the simulator knows these two
    lap_cm: float | None = None
    board: Callable[[], np.ndarray] | None = None


def open_rig(source: str, track: str = TRACKS[0]) -> Rig:
    config = load_link_config(LINK_CONFIG)
    if source == "car":
        return Rig(config, as_real_car(load_config(SIM_CONFIG), LINK_CONFIG),
                   lambda: open_car_video(config))
    path = f"tracks/{track}.yaml"
    config, fake = make_fake(config, path)
    return Rig(config, fake.sim.config, lambda: fake,
               lambda: fake.sim.ground_truth().progress_cm, load_track(path).length_cm,
               Board(fake.sim).draw)


class CarSession:
    """Phases: idle -> connecting -> ready -> (tool -> ready) -> disconnecting -> idle.

    One thread owns the car from connect to disconnect. Request threads only change flags,
    except for STOP, which sends its zero to the car by itself.
    """

    def __init__(self, runs_root: Path = Path("runs"), only_sim: bool = False,
                 open_rig: Callable[[str, str], Rig] = open_rig,
                 make_driver: Callable[..., LaneDriver] = build_driver) -> None:
        self._runs_root, self._only_sim = runs_root, only_sim
        self._open_rig, self._make_driver = open_rig, make_driver
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._leaving = threading.Event()
        self._link: SafeLink | None = None
        self._window: WebWindow | None = None
        self._questions: Questions | None = None
        self._tool = ""
        self._newest: dict[str, int] = {}  # page -> number of its last driving request
        self._max_pct = load_link_config(LINK_CONFIG).max_speed_pct
        self._phase, self._source, self._mode = "idle", "", "race"
        self._track = TRACKS[0]
        self._player = Player()
        self._limit = min(START_LIMIT_PCT, self._max_pct)
        self._error, self._detail, self._result = "", "", None
        self._laps = LapClock(None)
        self.permit, self.held, self.feed = DrivePermit(), HeldButtons(), VideoFeed()

    # What the buttons do

    def connect(self, source: str, track: str = TRACKS[0]) -> None:
        if source not in SOURCES or track not in TRACKS:
            raise ValueError("source or track")
        if self._only_sim and source != "sim":
            raise Refused("only_sim")
        with self._lock:
            if self._phase != "idle":
                raise Refused("busy")
            self._phase, self._source, self._track = "connecting", source, track
            self._error, self._detail, self._result = "", "", None
            self._laps = LapClock(None)
            self._leaving.clear()
            # Not a daemon: Python waits for it at exit, so the car always gets its stop.
            self._thread = threading.Thread(target=self._run, args=(source, track),
                                            name="car-session")
            self._thread.start()

    def disconnect(self) -> None:
        self._halt("disconnect")
        with self._lock:
            if self._phase == "idle":
                return
            self._phase = "disconnecting"
            self._leaving.set()
            if self._window:
                self._window.leave.set()

    def close(self) -> None:
        self.disconnect()
        if self._thread:
            self._thread.join()
        self.feed.close()
        self._player.close()

    def choose(self, mode: str, limit: float) -> None:
        if mode not in MODES or type(limit) not in (int, float) or not 0 < limit <= self._max_pct:
            raise ValueError("mode or limit")
        with self._lock:
            if self._phase not in ("idle", "ready"):
                raise Refused("busy")
            if self.permit.number():
                raise Refused("driving")
            changed, self._mode, self._limit = mode != self._mode, mode, float(limit)
            if self._phase == "ready":
                self._link.limit_pct = self._limit
                if changed:  # start the loop again, so the picture shows the new driver
                    self._phase = "connecting"
                    self._window.leave.set()

    def go(self, page: str, seq: int) -> None:
        with self._lock:
            self._refuse_late(page, seq)
            if self._phase != "ready":
                raise Refused("not_ready")
            if self.permit.number():
                raise Refused("driving")
            if not self._window.video:
                raise Refused("no_video")
            self._result = None
            self.held.release()
            self.permit.grant(page)

    def stop(self, page: str, seq: int) -> None:
        """Anyone may stop. Does not wait for the lock, so nothing can hold it up."""
        self._halt("stop")
        self._newest[page] = max(seq, self._newest.get(page, 0))

    def hold(self, page: str, seq: int, wheel: float, gas: bool) -> None:
        if type(wheel) not in (int, float) or not 0 <= wheel <= 100 or type(gas) is not bool:
            raise ValueError("wheel or gas")
        with self._lock:
            self._refuse_late(page, seq)
            if not self.permit.number() or self.permit.pilot != page:
                raise Refused("not_driving")
            self.held.press(wheel, gas)
            if not gas and self._mode == "manual" and self._link.last[1]:
                self._link.stop()

    def beat(self, page: str, driving: bool) -> None:
        if driving:
            self.permit.beat(page)

    def lap(self) -> None:
        if self._source != "car":
            raise Refused("sim_counts")
        self._laps.mark()

    def tool(self, page: str, name: str) -> None:
        if name not in TOOLS:
            raise ValueError("tool")
        with self._lock:
            if self._phase != "ready" or self.permit.number():
                raise Refused("not_ready")
            self._phase, self._tool, self._result = "tool", name, None
            self.permit.grant(page)
            self._window.leave.set()

    def answer(self, question_id: int, answer: str) -> None:
        questions = self._questions
        if questions is None or not questions.answer(question_id, answer):
            raise Refused("old_question")

    def runs(self) -> list[dict]:
        """Only complete ones, and after them the races of the project."""
        window = self._window
        unfinished = set(window.unfinished) if window else set()
        return [run for run in list_runs(self._runs_root) + list_runs(RACES)
                if run["name"] not in unfinished]

    def find_file(self, run: str, file: str) -> Path | None:
        return find_run_file(self._runs_root, run, file) or find_run_file(RACES, run, file)

    def picture(self, run: str, file: str, at_s: float) -> bytes | None:
        """One moment of a saved drive. Not while driving: the car needs this computer."""
        if not 0 <= at_s < math.inf:
            raise ValueError("time")
        if self.permit.number():
            self._player.close()
            raise Refused("driving")
        path = self.find_file(run, file)
        return self._player.picture(path, at_s) if path and path.suffix == ".mp4" else None

    def state(self, page: str) -> dict:
        """Everything the page shows, ready for JSON."""
        moving = self.permit.number() != 0
        window, link, questions = self._window, self._link, self._questions
        phase = self._phase
        if phase == "ready":  # the page needs to see a picture before it can offer GO
            started = window is not None and window.started
            phase = "driving" if moving else "ready" if started else "connecting"
        return {
            **STILL, **(window.status if window else {}), "phase": phase,
            "source": self._source, "only_sim": self._only_sim, "driver": self._mode,
            "track": self._track, "board": self.feed.board is not None,
            "limit": self._limit, "max_limit": self._max_pct,
            "pilot": moving and self.permit.pilot == page, "reason": self.permit.reason,
            "video": bool(window and window.video),
            "link_error": (link.error if link else None) or "",
            "save_error": window.save_error if window else "",
            "error": self._error, "detail": self._detail,
            "seconds": round(self._laps.seconds(), 2),
            "laps": [round(lap, 2) for lap in self._laps.laps_s],
            "tool": self._tool if phase == "tool" else "", "result": self._result,
            "question": questions.current if questions else None}

    # Inside

    def _halt(self, reason: str) -> None:
        self.permit.revoke(reason)
        self.held.release()
        if link := self._link:
            link.stop()

    def _refuse_late(self, page: str, seq: int) -> None:
        """A press can be stuck in the network and arrive after the release or STOP."""
        if seq <= self._newest.get(page, 0):
            raise Refused("late")
        self._newest[page] = seq

    def _run(self, source: str, track: str) -> None:
        try:
            rig = self._open_rig(source, track)
            self.feed.board = rig.board
            with only_program() if source == "car" else nullcontext(), \
                    CameraStream(rig.open_capture, rig.config.fps,
                                 rig.config.video_timeout_s) as stream:
                if self._wait_for_video(stream):
                    self._laps = LapClock(rig.lap_cm)
                    while not self._leaving.is_set():
                        self._run_tool(rig, stream) if self._tool else self._drive(rig, stream)
                elif not self._leaving.is_set():
                    self._error = "no_video"
        except Exception as problem:  # noqa: BLE001 - the car is stopped by now: tell the page
            self._error, self._detail = "crash", f"{type(problem).__name__}: {problem}"
        finally:
            self.permit.revoke("ended")
            self.feed.publish(None)
            self.feed.board = None
            with self._lock:
                self._window = self._link = self._questions = None
                self._phase, self._tool = "idle", ""

    def _wait_for_video(self, stream: CameraStream) -> bool:
        end_s = time.monotonic() + FIRST_FRAME_S
        while time.monotonic() < end_s and not self._leaving.is_set():
            try:
                stream.read(0.2)
                return True
            except VideoLostError:
                pass
        return False

    def _drive(self, rig: Rig, stream: CameraStream) -> None:
        """The ordinary driving loop, until the page chooses a tool or disconnects."""
        configs = tuple(f for f in (SIM_CONFIG, LINK_CONFIG, DRIVER_CONFIG, RACE_CONFIG)
                        if Path(f).exists())
        with CarLink(rig.config) as car_link:
            self._link = link = SafeLink(car_link, self.permit, self._limit)
            while not self._leaving.is_set() and not self._tool:
                window = WebWindow(
                    self.permit, self.feed, self._laps,
                    lambda: self._make_driver(self._mode, rig.sim, self._limit, self.held),
                    lambda: RunRecorder(new_run_folder(self._runs_root), rig.config.fps, configs),
                    rig.progress_cm)
                with self._lock:
                    self._window = window
                    if self._phase == "connecting":
                        self._phase = "ready"
                    elif self._phase != "ready":
                        window.leave.set()
                try:
                    drive(stream, link, window, window, window.make_driver,
                          rig.config.video_timeout_s)
                finally:
                    link.stop()
                    window.finish()

    def _run_tool(self, rig: Rig, stream: CameraStream) -> None:
        name = self._tool
        config, limit = link_settings(name, rig.config, self._limit)
        camera = ToolStream(stream, self.permit, self.feed)
        self._questions = questions = Questions(camera)
        lines: list[str] = []
        try:
            with CarLink(config) as car_link:
                self._link = link = SafeLink(car_link, self.permit, limit)
                lines = run_tool(name, link, camera, questions.ask,
                                 self._runs_root / "car_check.jpg", config)
        except ToolStopped:
            pass
        except VideoLostError:
            self._error = "video_lost"
        self.permit.revoke("done")
        with self._lock:
            self._questions, self._tool = None, ""
            self._result = {"tool": name, "lines": lines} if lines else None
            if self._phase == "tool":
                self._phase = "connecting"  # _drive makes it ready
