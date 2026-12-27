"""Compare the drivers on laps without obstacles.

    python -m tools.race_benchmark                                 20 cm circle, 3 speeds
    python -m tools.race_benchmark --circle 26 --speeds 30,40
    python -m tools.race_benchmark --circle 26 --circle-left 31
    python -m tools.race_benchmark --top 83 --tracks pink_1+       faster car, bad dashes
    python -m tools.race_benchmark --wrong                         a car that is not as believed

A lap counts only if the whole car stayed in the lane. The drivers see camera frames only;
the true position is used here for scoring.
"""
from __future__ import annotations

import argparse
import math
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace

import cv2

from src.control.lane_driver import LaneDriver, load_driver_config, with_speed
from src.control.race_driver import RaceDriver
from src.control.recovery import SafeRaceDriver, load_recovery_config
from src.core.config import CameraConfig, CarConfig, SimConfig, load_config
from src.planning.speed_profile import RaceConfig, load_race_config
from src.sim.simulator import Simulator
from src.sim.track import Track, load_track, random_variation

WORKERS = 2
DRIVERS = ("lane", "race", "safe")  # safe: race, and back up after leaving the road
BAD_DASHES = {"dash_length_cm": (0.5, 7.0), "dash_gap_cm": (1.0, 15.0)}
TRACKS = ("pink_1", "reversed", "var1", "var2", "var3")
# How the simulated car differs from what the driver believes about it.
WRONG_CARS: dict[str, dict[str, float]] = {
    "slower": {"max_speed_cm_s": 0.7},
    "faster": {"max_speed_cm_s": 1.3},
    "late 0.18": {"command_latency_s": 0.18 / 0.12},
    "late 0.25": {"command_latency_s": 0.25 / 0.12},
    "late 0.35": {"command_latency_s": 0.35 / 0.12},
}


@dataclass(frozen=True)
class Job:
    driver: str
    track: str
    speed_pct: float
    circle_right_cm: float = 20.0
    circle_left_cm: float = 20.0
    seconds: float = 60.0
    top_speed_cm_s: float = 47.0  # at 100%
    wrong: dict[str, float] = field(default_factory=dict)  # true value / believed value


@dataclass(frozen=True)
class Score:
    laps: float
    lane_exits: int
    outside_s: float       # time with part of the car outside the lane
    lap_times: tuple[float, ...]

    @property
    def lap_s(self) -> float:
        """Mean time of the full laps, without the start from standstill if possible."""
        laps = self.lap_times[1:] or self.lap_times
        return sum(laps) / len(laps) if laps else math.nan


def steer_deg(circle_cm: float, wheelbase_cm: float) -> float:
    """Wheel angle that drives a circle of this diameter (at the rear axle)."""
    return math.degrees(math.atan(2 * wheelbase_cm / circle_cm))


def believed_config(circle_right_cm: float, circle_left_cm: float,
                    top_speed_cm_s: float = 47.0) -> SimConfig:
    """Half resolution, which is faster, and the asked turning circles."""
    config = load_config("configs/sim.yaml")
    wheelbase = config.car.wheelbase_cm
    car = replace(config.car, max_speed_cm_s=top_speed_cm_s,
                  max_steer_right_deg=steer_deg(circle_right_cm, wheelbase),
                  max_steer_left_deg=steer_deg(circle_left_cm, wheelbase))
    return replace(config, camera=half_resolution(config.camera), car=car)


def half_resolution(c: CameraConfig) -> CameraConfig:
    return replace(c, width_px=c.width_px // 2, height_px=c.height_px // 2, fx_px=c.fx_px / 2,
                   fy_px=c.fy_px / 2, cx_px=c.cx_px / 2, cy_px=c.cy_px / 2)


def true_car(car: CarConfig, wrong: dict[str, float]) -> CarConfig:
    return replace(car, **{name: getattr(car, name) * share for name, share in wrong.items()})


def find_track(name: str) -> Track:
    """pink_1, reversed, or var1, var2, ... With a + at the end the dashes are badly drawn."""
    if name.endswith("+"):
        return replace(find_track(name[:-1]), **BAD_DASHES)
    track = load_track("tracks/pink_1.yaml")
    if name == "pink_1":
        return track
    if name == "reversed":
        return track.reversed()
    return random_variation(track, int(name.removeprefix("var")))


def score(config: SimConfig, track: Track, driver: LaneDriver, seconds: float) -> Score:
    sim = Simulator(config, track)
    lap_times, exits, outside, was_out, lap_start = [], 0, 0, False, 0.0
    time_s, frame = sim.read()
    for _ in range(round(seconds * sim.fps())):
        sim.send(*driver.decide(time_s, frame))
        time_s, frame = sim.read()
        state = sim.ground_truth()
        exits += state.lane_exit and not was_out
        outside += state.lane_exit
        was_out = state.lane_exit
        if state.laps > len(lap_times):
            lap_times.append(time_s - lap_start)
            lap_start = time_s
    return Score(state.progress_cm / track.length_cm, exits, outside / sim.fps(),
                 tuple(lap_times))


def run(job: Job, race: RaceConfig | None = None) -> Score:
    believed = believed_config(job.circle_right_cm, job.circle_left_cm, job.top_speed_cm_s)
    settings = with_speed(load_driver_config("configs/driver.yaml"), job.speed_pct, believed.car)
    if job.driver == "lane":
        driver = LaneDriver(settings, believed.car, believed.camera)
    else:
        race = race or load_race_config("configs/race.yaml")
        driver = RaceDriver(settings, believed.car, believed.camera, race) \
            if job.driver == "race" else \
            SafeRaceDriver(settings, believed.car, believed.camera, race,
                           recovery=load_recovery_config("configs/recovery.yaml"))
    truth = replace(believed, car=true_car(believed.car, job.wrong))
    return score(truth, find_track(job.track), driver, job.seconds)


def run_all(jobs: list[Job], work: Callable[[Job], Score] = run) -> list[Score]:
    # One core per worker: OpenCV's own threads would only compete with each other.
    with ProcessPoolExecutor(WORKERS, initializer=cv2.setNumThreads, initargs=(1,)) as pool:
        return list(pool.map(work, jobs))


def report(jobs: list[Job], scores: list[Score]) -> str:
    lines = ["| Speed % | Car | Track | Driver | Lap s | Laps/min | Lane exits | Outside s |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for job, s in zip(jobs, scores):
        car = ", ".join(f"{k} x{v:.2f}" for k, v in job.wrong.items()) or "as believed"
        lap = f"{s.lap_s:.1f}" if s.lap_times else "-"
        lines.append(f"| {job.speed_pct:.0f} | {car} | {job.track} | {job.driver} | {lap} "
                     f"| {60 * s.laps / job.seconds:.2f} | {s.lane_exits} | {s.outside_s:.1f} |")
    for name in DRIVERS:
        exits = [s.lane_exits for job, s in zip(jobs, scores) if job.driver == name]
        if exits:
            lines += ["", f"{name}: {exits.count(0)} of {len(exits)} runs without a lane exit."]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--circle", type=float, default=20.0, help="full-lock circle in cm")
    parser.add_argument("--circle-left", type=float, help="if different when turning left")
    parser.add_argument("--speeds", default="30,40,60", help="speed limits in %%")
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--top", type=float, default=47.0, help="cm/s at 100%%: 47 to 83")
    parser.add_argument("--tracks", default=",".join(TRACKS),
                        help="also var4, var5, ... A + at the end: badly drawn dashes")
    parser.add_argument("--drivers", default="lane,safe", help="lane, race, safe")
    parser.add_argument("--wrong", action="store_true", help="cars that are not as believed")
    args = parser.parse_args()
    left = args.circle_left or args.circle
    jobs = [Job(driver, track, float(speed), args.circle, left, args.seconds,
                args.top, wrong)
            for speed in args.speeds.split(",")
            for wrong in (WRONG_CARS.values() if args.wrong else [{}])
            for track in args.tracks.split(",") for driver in args.drivers.split(",")]
    print(f"Circle {args.circle:.0f} cm right, {left:.0f} cm left, 100% = {args.top:.0f} cm/s, "
          f"{args.seconds:.0f} s per run\n")
    print(report(jobs, run_all(jobs)))


if __name__ == "__main__":
    main()
