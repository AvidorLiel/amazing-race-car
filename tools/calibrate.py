"""Measure the car from a recorded drive: how fast it is, how far its wheels turn, and what is straight.

    python -m tools.calibrate              the last drive in runs/. It needs about half a minute of driving
    python -m tools.calibrate runs/...     another one

The black lines on the board do not move. So the lines of each picture, moved and turned as the car drove, must
lie on the lines of the picture before (a rigid transformation). We try every distance and every turn, and keep
what fits best. Then we ask: which car would drive like that with the same commands? That tells its speed and
its steering. They are saved in configs/my_car.yaml, and win over configs/real.yaml. Do it again for every car:
two cars of the same model can differ a lot. To forget it all, delete that file.
"""
from __future__ import annotations

import argparse
import csv
import math
from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np
import yaml

from src.car.broken_picture import is_broken
from src.car.link import LinkConfig, load_link_config
from src.control.lane_driver import load_driver_config
from src.core.config import MY_CAR, CameraConfig, CarConfig, as_real_car, load_config
from src.core.types import WHEEL_STRAIGHT
from src.perception.bev import PX_PER_CM, BirdsEyeView
from src.perception.road import RoadSegmenter
from src.perception.speedometer import SHRINK, arc_between, distances
from tools.calibrate_camera import video_frames
from tools.camera_angle import last_drive

MAX_WAIT_S = 0.2               # between two pictures
BESIDE_ROAD_CM = 1.0           # lines further out are chairs and people. They only spoil the answer
OLD_UNSURE_DEG = 3.0
WINDOW_S = 0.5                 # turns are added up over this time: pictures arrive unevenly
DELAYS_S = np.arange(0.06, 0.45, 0.02)
UNSURE_RAD = math.radians(4)   # a window that is further off than this counts less
MIN_WINDOWS = 40
SAMPLE_S = 0.01


@dataclass(frozen=True)
class Drive:
    """One row for each picture. cm and turned: since the last clear picture, which came at since_s. They are
    not a number if the lines do not tell."""

    time_s: np.ndarray
    wheel: np.ndarray
    speed: np.ndarray
    cm: np.ndarray
    turned: np.ndarray
    since_s: np.ndarray


@dataclass(frozen=True)
class Measured:
    top_cm_s: float            # the speed at 100 %, by the speed at the commands of this drive
    left_deg: float            # with the wheel at 0, 50 and 100 %. To the right is positive
    straight_deg: float
    right_deg: float
    delay_s: float             # from the picture to the turn, with the time that the wheels need
    windows: int
    error_deg: float           # of the turn in half a second. Most of it: pictures that came late


def watch(folder: Path, camera: CameraConfig, lane_cm: float) -> Drive:
    """How far the car drove and turned between every picture of a recording and the one before."""
    with open(folder / "commands.csv", newline="") as file:
        rows = list(csv.DictReader(file))
    times, wheel, speed = (np.array([float(row[name]) for row in rows]) for name in ("time", "wheel", "speed"))
    segmenter, view, before, before_s = RoadSegmenter(camera, lane_cm), None, None, -math.inf
    cm, turned, since = (np.full(len(times), np.nan) for _ in range(3))
    grow = np.ones((2 * round(BESIDE_ROAD_CM * PX_PER_CM) + 1,) * 2, np.uint8)
    for k, frame in zip(range(len(times)), video_frames(str(folder / "raw.mp4"), every_s=0)):
        if is_broken(frame):
            continue
        view = view or BirdsEyeView(camera, (frame.shape[1], frame.shape[0]))
        road = segmenter.segment(view.warp(frame), view)
        if not road.mask.any():
            continue
        near = (cv2.dilate(road.mask.astype(np.uint8), grow) > 0) & segmenter.floor
        lines, floor = (a[::SHRINK, ::SHRINK] for a in ((segmenter.ink > 0) & near, near))
        if times[k] - before_s < MAX_WAIT_S:
            cm[k], turned[k] = arc_between(before, lines)
            since[k] = before_s
        before, before_s = distances(lines, floor), times[k]
    return Drive(times, wheel, speed, cm, turned, since)


def windows(drive: Drive) -> list[tuple[int, int]]:
    """First and last picture of each half second in which the car drove forward, and the turn from one clear
    picture to the next is known all the way."""
    clear = np.flatnonzero(np.isfinite(drive.turned))
    stopped = np.flatnonzero(drive.speed <= 0)
    found = []
    for n, first in enumerate(clear):
        for before, last in pairwise(clear[n:]):
            if drive.since_s[last] != drive.time_s[before]:
                break
            if drive.time_s[last] - drive.time_s[first] >= WINDOW_S:
                if not np.any((stopped >= first) & (stopped <= last)):
                    found.append((int(first), int(last)))
                break
    return found


def measure(drive: Drive, car: CarConfig) -> Measured | None:
    """None if there is not enough clear driving in the recording. car: the settings until now."""
    parts, clear = windows(drive), np.flatnonzero(np.isfinite(drive.cm) & (drive.speed > 0))
    if len(parts) < MIN_WINDOWS or len(clear) < MIN_WINDOWS:
        return None
    first, last = np.array(parts).T
    clock = np.arange(drive.time_s[0] - 1, drive.time_s[-1] + SAMPLE_S, SAMPLE_S)
    at, since = (np.round((times - clock[0]) / SAMPLE_S).astype(int)
                 for times in (drive.time_s, np.nan_to_num(drive.since_s)))

    # How far would a car with a top speed of 1 cm/s get with these commands?
    share = _follow(drive.time_s, drive.speed / 100, clock, car.command_latency_s, car.speed_time_constant_s, 0)
    way = np.concatenate([[0], np.cumsum(share) * SAMPLE_S])
    top = float(drive.cm[clear].sum() / (way[at[clear]] - way[since[clear]]).sum())

    turned = np.cumsum(np.nan_to_num(drive.turned))
    angle, best = turned[last] - turned[first], None
    for delay_s in DELAYS_S:
        wheel = _follow(drive.time_s, drive.wheel, clock, delay_s, car.steer_time_constant_s, WHEEL_STRAIGHT)
        # The cm of each window with the wheel at 0, 50 and 100 %. In between: a part of both
        cm = np.stack([np.interp(wheel, (0, WHEEL_STRAIGHT, 100), unit) for unit in np.eye(3)]) * share * top
        so_far = np.concatenate([np.zeros((3, 1)), np.cumsum(cm, axis=1) * SAMPLE_S], axis=1)
        driven, weight = (so_far[:, at[last]] - so_far[:, at[first]]).T, np.ones(len(angle))
        for _ in range(12):
            bends = np.linalg.lstsq(driven * weight[:, None], angle * weight, rcond=None)[0]
            off = np.abs(angle - driven @ bends)
            weight = np.sqrt(1 / np.maximum(1, off / UNSURE_RAD))
        error = float(np.minimum(off, 4 * UNSURE_RAD).mean())
        if best is None or error < best[0]:
            best = error, delay_s, bends, driven, weight
    error, delay_s, bends, driven, weight = best
    # A drive with few turns to one side tells little about that side. So the old values count too, as if
    # they were known to OLD_UNSURE_DEG. And windows that overlap tell the same thing twice
    moments = np.unique(np.concatenate([np.arange(at[a], at[b]) for a, b in parts]))
    overlap = len(parts) * WINDOW_S / (len(moments) * SAMPLE_S)
    old = np.tan(np.radians((-car.max_steer_left_deg, 0, car.max_steer_right_deg))) / car.wheelbase_cm
    trust_new = 1 / (overlap * (1.25 * error) ** 2)
    trust_old = (car.wheelbase_cm / math.radians(OLD_UNSURE_DEG)) ** 2
    rows = driven * weight[:, None]
    bends = np.linalg.solve(rows.T @ rows * trust_new + np.eye(3) * trust_old,
                            rows.T @ (angle * weight) * trust_new + old * trust_old)
    left, straight, right = (float(a) for a in np.degrees(np.arctan(car.wheelbase_cm * bends)))
    return Measured(top, left, straight, right, float(delay_s), len(parts), math.degrees(error))


def _follow(time_s: np.ndarray, command: np.ndarray, clock: np.ndarray, delay_s: float, lag_s: float,
            rest: float) -> np.ndarray:
    """What the car does at each moment of the clock, if it answers late and not at once."""
    known = np.searchsorted(time_s, clock - delay_s + 1e-9, side="right") - 1
    asked = np.where(known >= 0, command[np.maximum(known, 0)], rest)
    answer, now, step = np.empty(len(clock)), rest, 1 - math.exp(-SAMPLE_S / lag_s)
    for i, value in enumerate(asked):
        now += (value - now) * step
        answer[i] = now
    return answer


def problem(seen: Measured) -> str | None:
    """Why this answer cannot be right. A wrong one would make the car drive worse."""
    if not 20 <= seen.top_cm_s <= 150:
        return f"a top speed of {seen.top_cm_s:.0f} cm/s is not possible for this car"
    if not (8 <= -seen.left_deg <= 35 and 8 <= seen.right_deg <= 35) or abs(seen.straight_deg) > 8:
        return (f"wheels that turn {-seen.left_deg:.0f} degrees to the left and {seen.right_deg:.0f} to the "
                f"right, and {seen.straight_deg:+.0f} at 50%, are not possible for this car")
    return None


def new_settings(seen: Measured, link: LinkConfig) -> tuple[dict[str, int], dict[str, float]]:
    """The values for the sections link and car. link: the settings of the recorded drive."""
    # Between two bytes that we know, the angle of the wheels changes evenly
    side, angle = link.steer_right_byte, seen.right_deg
    if seen.straight_deg > 0:
        side, angle = link.steer_left_byte, seen.left_deg
    share = seen.straight_deg / (seen.straight_deg - angle)
    center = link.steer_center_byte + (side - link.steer_center_byte) * share
    return ({"steer_center_byte": round(center)},
            {"max_speed_cm_s": round(seen.top_cm_s, 1), "max_steer_left_deg": round(-seen.left_deg, 1),
             "max_steer_right_deg": round(seen.right_deg, 1)})


def save(changes: tuple[dict[str, int], dict[str, float]], configs: Path, source: str,
         ask: Callable[[str], str]) -> bool:
    if ask("Enter = drive with these numbers from now on, n = keep the old ones: ").strip():
        return False
    link, car = changes
    text = yaml.safe_dump({"link": link, "car": car}, sort_keys=False)
    (configs / MY_CAR).write_text(f"# Measured by tools.calibrate from {source}. These values win over "
                                  f"real.yaml.\n# Another car: calibrate again. To forget: delete this file\n"
                                  + text, encoding="utf-8")
    return True


def table(changes: tuple[dict[str, int], dict[str, float]], link: LinkConfig, car: CarConfig) -> str:
    """The numbers of the recorded drive, and the measured ones."""
    new_link, new_car = changes
    rows = [("", "in that drive", "measured"),
            ("speed at 100%", f"{car.max_speed_cm_s:.0f} cm/s", f"{new_car['max_speed_cm_s']:.0f} cm/s")]
    for side in ("left", "right"):
        old, new = getattr(car, f"max_steer_{side}_deg"), new_car[f"max_steer_{side}_deg"]
        circle_cm = 2 * car.wheelbase_cm / math.tan(math.radians(new))
        rows.append((f"wheels to the {side}", f"{old:.1f} degrees",
                     f"{new:.1f} degrees (circle of {circle_cm:.0f} cm)"))
    rows.append(("wheels straight", f"byte {link.steer_center_byte}", f"byte {new_link['steer_center_byte']}"))
    return "\n".join(f"{name:22}{old:16}{new}" for name, old, new in rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", nargs="?", type=Path, help="of a drive in runs/. Default: the last one")
    folder = parser.parse_args().folder or Path(last_drive()).parent
    print(f"Looking at {folder}. This takes about as long as the drive.")
    # The recording has the settings it was driven with. The numbers of today may be others already
    link = load_link_config(folder / "real.yaml")
    sim = as_real_car(load_config(folder / "sim.yaml"), folder / "real.yaml")
    seen = measure(watch(folder, sim.camera, load_driver_config(folder / "driver.yaml").lane_width_cm), sim.car)
    if seen is None:
        raise SystemExit("Not enough clear driving. Record at least half a minute, and end it with Q.")
    if wrong := problem(seen):
        raise SystemExit(f"Not saved: {wrong}. Record another drive.")
    changes = new_settings(seen, link)
    print("\n" + table(changes, link, sim.car) + "\n")
    if save(changes, Path("configs"), folder.name, input):
        print(f"Saved in configs/{MY_CAR}. To forget it, delete that file.")


if __name__ == "__main__":
    main()
