"""One recorded race in the simulator, with the same driver and files as on the real car.

    python -m tools.sim_race                       60 s on pink_1
    python -m tools.sim_race --reverse --speed 60
    python -m tools.sim_race --our-car --track white_1 --speed 40
                                                   the car we measured, on our white board
    python -m tools.sim_race --circle 26           a car that turns in a 26 cm circle
    python -m tools.sim_race --cuts 1              the video is cut every few seconds
    python -m tools.sim_race --our-car --track pink_2 --speed 40 --late 1 --full-speed 95
                                                   pictures come late, as in our recorded race, and the
                                                   battery is fuller than the driver believes
    python -m tools.sim_race --our-car --track white_1 --speed 40 --late 1 --broken 1
                                                   and every few seconds the pictures lose parts
    python -m tools.sim_race --pencil 1            a pencil sketch is still visible on the sheet

Makes runs/<time>/ with raw.mp4, overlay.mp4, commands.csv and telemetry.csv, and prints the
laps. The driver sees only the camera. The true position is used only to count.
"""
from __future__ import annotations

import argparse
import math
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from src.car.broken_picture import is_broken
from src.car.session import describe
from src.core.config import SimConfig, as_real_car, load_config
from src.core.types import WHEEL_STRAIGHT
from src.perception.overlay import draw_race
from src.recorder.run_recorder import RunRecorder, new_run_folder
from src.sim.late_video import MOTOR_S, BrokenVideo, LateVideo, recorded_hold_ups
from src.sim.pencil import pencil_sketch
from src.sim.simulator import SHEET_PX_PER_CM, Simulator
from src.sim.track import Track, load_track, random_variation
from src.web.drivers import HeldButtons, build_driver


OUR_FPS = 18.0                  # [measured] pictures a second in the drives of 27.12
SWING_PCT = 15.0                # the wheel is on a side when it is this far from straight


@dataclass(frozen=True)
class Race:
    laps: float
    lap_times: tuple[float, ...]
    lane_exits: int
    backed_up: int
    swings: int                 # how many times the wheel went from one side to the other


class SteadyVideo:
    """A picture at every step of the simulator, without the missing ones."""

    def __init__(self, sim: Simulator, missing: np.ndarray) -> None:
        self._sim, self._missing, self._step = sim, missing, 0

    def read(self) -> tuple[float, np.ndarray | None] | None:
        """The time, and the picture: None if it is missing. Nothing after the last one."""
        if self._step == len(self._missing):
            return None
        self._step += 1
        if self._missing[self._step - 1]:
            self._sim.advance()
            return self._step / self._sim.fps(), None
        return self._sim.read()

    def send(self, wheel_pct: float, speed_pct: float) -> None:
        self._sim.send(wheel_pct, speed_pct)


def race(config: SimConfig, track: Track, speed_pct: float, seconds: float,
         folder: Path | None = None, cuts: int | None = None, pencil: int | None = None,
         late: int | None = None, full_speed_cm_s: float | None = None,
         broken: int | None = None, really: dict[str, float] | None = None) -> Race:
    """full_speed_cm_s: what the car really drives at 100%. really: other values of the car that differ
    from the settings. The driver knows only the settings."""
    sheet = None if pencil is None else pencil_sketch(track, SHEET_PX_PER_CM, pencil)
    car = replace(config.car, max_speed_cm_s=full_speed_cm_s or config.car.max_speed_cm_s,
                  **(really or {}))
    if late is not None:
        car = replace(car, command_latency_s=MOTOR_S)
    sim = Simulator(replace(config, car=car), track, sheet)
    video = SteadyVideo(sim, missing_pictures(round(seconds * sim.fps()), sim.fps(), cuts)) \
        if late is None else LateVideo(sim, seconds, recorded_hold_ups(seconds, late))
    if broken is not None:
        video = BrokenVideo(video, seconds, broken)
    driver = build_driver("race", config, speed_pct, HeldButtons())
    recorder = RunRecorder(folder, sim.fps(), wait=True) if folder else None
    lap_times: list[float] = []
    lap_start, exits, backed_up, was_out, was_back = 0.0, 0, 0, False, False
    swings, side = 0, 0
    try:
        while (news := video.read()) is not None:
            time_s, frame = news
            blind = frame is None or is_broken(frame)
            wheel, speed = driver.coast(time_s) if blind else driver.decide(time_s, frame)
            video.send(wheel, speed)
            if speed > 0 and abs(wheel - WHEEL_STRAIGHT) > SWING_PCT:
                now = 1 if wheel > WHEEL_STRAIGHT else -1
                swings, side = swings + (now == -side), now
            if recorder and frame is not None:
                recorder.add(time_s, frame, draw_race(frame, driver, wheel, speed), wheel, speed,
                             describe(driver, frame, armed=True))
            state = sim.ground_truth()
            exits += state.lane_exit and not was_out
            backed_up += speed < 0 and not was_back
            was_out, was_back = state.lane_exit, speed < 0
            if state.laps > len(lap_times):
                lap_times.append(time_s - lap_start)
                lap_start = time_s
    finally:
        if recorder:
            recorder.close()
    if recorder and recorder.error:
        raise OSError(recorder.error)
    return Race(state.progress_cm / track.length_cm, tuple(lap_times), exits, backed_up, swings)


def our_car(config: SimConfig) -> SimConfig:
    """The simulated car with everything that we measured on the real one."""
    real = as_real_car(config, "configs/real.yaml")
    return replace(real, camera=replace(real.camera, fps=OUR_FPS))


def missing_pictures(count: int, fps: float, cuts: int | None) -> np.ndarray:
    """Which pictures never arrive. cuts: seed of random cuts of 0.2 to 0.9 s, or None."""
    missing = np.zeros(count, bool)
    if cuts is not None:
        rng, start_s = np.random.default_rng(cuts), 2.0
        while start_s * fps < count:
            length_s = rng.uniform(0.2, 0.9)
            missing[int(start_s * fps):int((start_s + length_s) * fps)] = True
            start_s += length_s + 0.3 + rng.exponential(2.5)
    return missing


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--speed", type=float, default=80.0, help="speed limit in %%")
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--reverse", action="store_true", help="drive the lap the other way")
    parser.add_argument("--track", default="pink_1", help="pink_1, pink_2 or white_1")
    parser.add_argument("--variation", type=int, help="seed of a random sheet")
    parser.add_argument("--our-car", action="store_true", help="the car we measured (real.yaml)")
    parser.add_argument("--circle", type=float, help="turning circle in cm, instead of sim.yaml")
    parser.add_argument("--cuts", type=int, help="cut the video now and then: seed of the cuts")
    parser.add_argument("--late", type=int, help="pictures come late, as in our recorded race: seed")
    parser.add_argument("--broken", type=int, help="pictures lose parts now and then: seed")
    parser.add_argument("--full-speed", type=float, help="cm/s at 100%% that the driver does not know")
    parser.add_argument("--pencil", type=int, help="draw a pencil sketch: seed of the sketch")
    args = parser.parse_args()
    config, track = load_config("configs/sim.yaml"), load_track(f"tracks/{args.track}.yaml")
    if args.our_car:
        config = our_car(config)
    if args.circle:
        angle = math.degrees(math.atan(2 * config.car.wheelbase_cm / args.circle))
        config = replace(config, car=replace(config.car, max_steer_left_deg=angle,
                                             max_steer_right_deg=angle))
    if args.variation is not None:
        track = random_variation(track, args.variation)
    if args.reverse:
        track = track.reversed()
    folder = new_run_folder()
    result = race(config, track, args.speed, args.seconds, folder, args.cuts, args.pencil,
                  args.late, args.full_speed, args.broken)
    print(f"laps in {args.seconds:.0f} s   {result.laps:.2f}")
    print("lap times      " + ", ".join(f"{t:.1f}" for t in result.lap_times) + " s")
    print(f"lane exits     {result.lane_exits}")
    print(f"backed up      {result.backed_up} times")
    print(f"wheel changed side {result.swings} times")
    print(f"saved {folder}")


if __name__ == "__main__":
    main()
