"""Plans how fast to drive along the road ahead.

1. Smooth the path and measure how sharply it bends.
2. Every point gets a speed limit: sideways grip, and how far the car would drift off the
   road before the steering can react.
3. Going backward from the end of the visible road (where the car must be able to stand
   still), lower the speeds so that braking can start in time.
4. Going forward from the car, raise the speed only as quickly as the motor can.
5. The command is for the moment it takes effect, a little stronger than the planned speed
   while speeding up and a little weaker while braking, because the motor responds slowly.
"""
from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np
import yaml

from src.core.config import CarConfig, build_section
from src.core.road import SpeedPlan

STEP_CM = 1.0
MIN_ROAD_CM = 2.0
MAY_BE_ZERO = ("min_drive_pct", "turn_early_s", "side_margin_cm",
               "center_pull", "gentle")
HOLD_SHARE = 0.15              # less than this share of full acceleration counts as holding


@dataclass(frozen=True)
class RaceConfig:
    max_accel_cm_s2: float
    max_brake_cm_s2: float
    max_lateral_cm_s2: float
    max_drift_cm: float
    min_drive_pct: float
    horizon_s: float
    smooth_cm: float
    lookahead_cm: float
    turn_early_s: float
    side_margin_cm: float
    center_pull: float
    gentle: float
    min_road_confidence: float
    trusted_ahead_cm: float
    learned_ahead_cm: float
    blind_full_speed_s: float
    blind_pct: float
    measured_speeds: tuple[tuple[float, float], ...]  # (command %, cm/s), none or two

    def __post_init__(self) -> None:
        points = tuple(tuple(map(float, point)) for point in self.measured_speeds)
        object.__setattr__(self, "measured_speeds", points)
        if points and (len(points) != 2 or any(len(p) != 2 for p in points)
                       or points[0][0] >= points[1][0] or points[0][1] >= points[1][1]):
            raise ValueError("race.measured_speeds must be empty or two [percent, cm/s] points, "
                             "the slower one first")
        for f in fields(self):
            if f.name != "measured_speeds" and getattr(self, f.name) <= 0 \
                    and f.name not in MAY_BE_ZERO:
                raise ValueError(f"race.{f.name} must be positive")
        if not 0 <= self.min_drive_pct <= 100:
            raise ValueError("race.min_drive_pct must be in [0, 100]")
        if min(self.side_margin_cm, self.center_pull, self.gentle, self.turn_early_s) < 0:
            raise ValueError("race.side_margin_cm, center_pull, gentle and turn_early_s "
                             "cannot be negative")


def load_race_config(path: str | Path) -> RaceConfig:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return build_section(RaceConfig, "race", raw.get("race"))


def speed_at(command_pct: float, car: CarConfig, race: RaceConfig) -> float:
    """The speed in cm/s that the car settles at when it gets this command."""
    if command_pct <= 0 or (not race.measured_speeds
                            and command_pct < car.min_moving_speed_pct):
        return 0.0
    first_pct, first_cm_s, cm_s_per_pct = _speed_line(car, race)
    return max(0.0, first_cm_s + (command_pct - first_pct) * cm_s_per_pct)


def command_for(speed_cm_s: float, car: CarConfig, race: RaceConfig) -> float:
    """The opposite of speed_at."""
    first_pct, first_cm_s, cm_s_per_pct = _speed_line(car, race)
    return first_pct + (speed_cm_s - first_cm_s) / cm_s_per_pct


def _speed_line(car: CarConfig, race: RaceConfig) -> tuple[float, float, float]:
    """A straight line through the two measured points, or from zero to car.max_speed_cm_s."""
    (pct, cm_s), (pct_2, cm_s_2) = race.measured_speeds or ((0, 0), (100, car.max_speed_cm_s))
    return pct, cm_s, (cm_s_2 - cm_s) / (pct_2 - pct)


def plan_speed(path: np.ndarray, current_speed_cm_s: float, car: CarConfig,
               race: RaceConfig) -> SpeedPlan:
    """path: (forward, right) in cm, nearest first. Its end is the end of the visible road."""
    path = np.asarray(path, float).reshape(-1, 2)
    if not np.isfinite(path).all() or road_length(path) < MIN_ROAD_CM:
        return SpeedPlan()
    path = smooth_path(path, race.smooth_cm)
    steps = np.linalg.norm(np.diff(path, axis=0), axis=1)
    along = np.concatenate([[0], np.cumsum(steps)])

    limit = np.minimum(_bend_limit(path, car, race), _stop_limit(along, car))
    limit = _brake_in_time(limit, steps, race.max_brake_cm_s2)
    start = float(np.clip(current_speed_cm_s, 0, speed_at(100, car, race)))
    # Whatever is sent now changes nothing until the command arrives.
    blind_cm = start * car.command_latency_s
    speed = _drive(limit, steps, along, start, blind_cm, race)
    pace = np.maximum((speed[1:] + speed[:-1]) / 2, 1e-3)
    times = np.concatenate([[0], np.cumsum(steps / pace)])

    now = min(int(np.searchsorted(along, blind_cm)), len(steps) - 1)
    accel = (speed[now + 1] ** 2 - speed[now] ** 2) / (2 * steps[now])
    target_pct = _command(speed[now], accel, car, race)
    if limit[now] <= 0 or speed[now:].max() <= 0:
        target_pct = 0.0
    kept = times <= race.horizon_s
    return SpeedPlan(path[kept], speed[kept], times[kept], target_pct,
                     _action(target_pct, accel, race))


def road_length(path: np.ndarray) -> float:
    return float(np.linalg.norm(np.diff(path, axis=0), axis=1).sum())


def smooth_path(path: np.ndarray, window_cm: float) -> np.ndarray:
    """Points every centimeter, each the average of its neighborhood. The ends stay put."""
    steps = np.linalg.norm(np.diff(path, axis=0), axis=1)
    path = path[np.concatenate([[True], steps > 1e-6])]
    along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    count = max(3, round(along[-1] / STEP_CM) + 1)
    even = np.column_stack([np.interp(np.linspace(0, along[-1], count), along, path[:, k])
                            for k in range(2)])
    half = min(round(window_cm / STEP_CM / 2), count - 1)
    if half < 1:
        return even
    for _ in range(2):
        # Continue the path past both ends by turning it around, so the ends do not shrink.
        before = 2 * even[0] - even[half:0:-1]
        after = 2 * even[-1] - even[-2:-half - 2:-1]
        padded = np.vstack([before, even, after])
        even = np.column_stack([np.convolve(padded[:, k], np.ones(2 * half + 1), "valid")
                                for k in range(2)]) / (2 * half + 1)
    return even


def curvature(path: np.ndarray) -> np.ndarray:
    """1 / bend radius at each point. Positive bends to the right."""
    delta = np.diff(path, axis=0)
    heading = np.unwrap(np.arctan2(delta[:, 1], delta[:, 0]))
    steps = np.linalg.norm(delta, axis=1)
    inner = np.diff(heading) / ((steps[1:] + steps[:-1]) / 2)
    return np.concatenate([inner[:1], inner, inner[-1:]])


def _bend_limit(path: np.ndarray, car: CarConfig, race: RaceConfig) -> np.ndarray:
    # In a bend, going straight for a time t takes the car a*t*t/2 off the road (a = v*v/r).
    # That is what happens until the camera, the link and the steering have reacted.
    reaction = car.command_latency_s + car.steer_time_constant_s
    lateral = min(race.max_lateral_cm_s2, 2 * race.max_drift_cm / reaction ** 2)
    bend = np.maximum(np.abs(curvature(path)), 1e-6)
    return np.minimum(speed_at(100, car, race), np.sqrt(lateral / bend))


def _stop_limit(along: np.ndarray, car: CarConfig) -> np.ndarray:
    """After "stop" is sent the car still rolls for about the delay plus the motor's lag."""
    return (along[-1] - along) / (car.command_latency_s + car.speed_time_constant_s)


def _brake_in_time(limit: np.ndarray, steps: np.ndarray, brake: float) -> np.ndarray:
    limit = limit.copy()
    for i in range(len(steps) - 1, -1, -1):
        limit[i] = min(limit[i], np.sqrt(limit[i + 1] ** 2 + 2 * brake * steps[i]))
    return limit


def _drive(limit: np.ndarray, steps: np.ndarray, along: np.ndarray, start: float,
           blind_cm: float, race: RaceConfig) -> np.ndarray:
    """Speeds the car can really have: from its speed now, within what it can change."""
    speed = np.full(len(limit), start)
    for i, step in enumerate(steps):
        if along[i + 1] <= blind_cm:
            continue
        highest = np.sqrt(speed[i] ** 2 + 2 * race.max_accel_cm_s2 * step)
        lowest = np.sqrt(max(0.0, speed[i] ** 2 - 2 * race.max_brake_cm_s2 * step))
        speed[i + 1] = min(highest, max(lowest, limit[i + 1]))
    return speed


def _command(speed: float, accel: float, car: CarConfig, race: RaceConfig) -> float:
    wanted = speed + accel * car.speed_time_constant_s
    return float(np.clip(command_for(wanted, car, race), race.min_drive_pct, 100))


def _action(target_pct: float, accel: float, race: RaceConfig) -> str:
    if target_pct <= 0:
        return "stop"
    if accel > HOLD_SHARE * race.max_accel_cm_s2:
        return "accelerate"
    if accel < -HOLD_SHARE * race.max_brake_cm_s2:
        return "brake"
    return "hold"
