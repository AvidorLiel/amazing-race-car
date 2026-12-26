"""Drives by camera only, as fast as the road ahead allows.

Like LaneDriver, with three changes:
1. It follows the middle of the road between the two black borders. Hand-drawn dashes are
   uneven, so they are used only when the borders are not clear.
2. It does not aim at the middle of the road, but at a line inside the lane that this car can
   really drive: before a tight bend it swings to the outside (find_line).
3. The speed comes from the road ahead (src/planning/speed_profile.py).
"""
from __future__ import annotations

import copy
import math
from dataclasses import replace

import cv2
import numpy as np

from src.control.lane_driver import DriverConfig, LaneDriver, _densify
from src.core.config import CameraConfig, CarConfig
from src.core.road import Road, SpeedPlan
from src.core.types import WHEEL_STRAIGHT, Pose
from src.perception.lane import LaneEstimate
from src.perception.road import RoadSegmenter
from src.planning.speed_profile import RaceConfig, plan_speed, speed_at
from src.sim.car import CarModel

AGREE_CM = 1.5                 # this near the road seen a moment ago, it is surely the same road
OTHER_LANE_CM = 3.0            # this far from it, it is another lane
PREDICT_STEP_S = 0.02
MAX_DISAGREED = 3              # pictures in a row
JOIN_TOLERANCE_CM = 1.5        # between the road seen now and the road seen before

# Searching for the line
STEP_CM = 2.0
WHEEL_CHOICES = np.linspace(-1, 1, 9)      # share of full lock, left to right
MAX_LINE_CM = 36.0
KEEP_BEST = 300                            # lines kept after each step
SAME_PLACE = np.array([0.5, 0.5, math.radians(5)])  # closer than this, keep only the better one
OUTSIDE_COST = 20.0                        # per cm squared over the edge
WHEEL_CHANGE_COST = 0.15
# The map of distances from the middle of the road
CELLS_PER_CM = 5
MAP_BACK_CM, MAP_AHEAD_CM, MAP_SIDE_CM = 15.0, 50.0, 45.0


class MeasuredCar(CarModel):
    """Guesses the motion of the car with the speeds measured on the real one, if there are any."""

    def __init__(self, car: CarConfig, pose: Pose, race: RaceConfig) -> None:
        super().__init__(car, pose)
        self._race = race

    def target_speed(self, speed_pct: float) -> float:
        return speed_at(speed_pct, self._config, self._race)


class RaceDriver(LaneDriver):
    def __init__(self, config: DriverConfig, car: CarConfig, camera: CameraConfig,
                 race: RaceConfig) -> None:
        super().__init__(replace(config, lookahead_cm=race.lookahead_cm), car, camera)
        self._race = race
        self._motion = MeasuredCar(car, Pose(0, 0, 0), race)
        self._from_road = False
        self._disagreed = 0
        self.segmenter = RoadSegmenter(camera, config.lane_width_cm)
        self.road = Road(np.zeros((1, 1), bool))
        self.plan = SpeedPlan()
        self._line: np.ndarray | None = None  # where the car wants to drive, on the floor

    def _look(self, frame: np.ndarray) -> LaneEstimate:
        """The middle of the segmented road. If that is not clear, the dashes."""
        view = self.view(frame)
        flat = view.warp(frame)
        self.road = self.segmenter.segment(flat, view)
        center = self._believable(self.road.center, self.road.confidence)
        self._from_road = len(center) >= 2
        if self._from_road:
            return LaneEstimate(center, confidence=self.road.confidence)
        return self._detector.detect_flat(flat)

    def _believable(self, center: np.ndarray, confidence: float) -> np.ndarray:
        """The part of the seen road to believe, from its near end.

        Sometimes the lane next to ours is found, or the path crosses into it, with a fair
        confidence too. So the road is cut where it leaves the one seen a moment ago. If the
        two disagree for several pictures in a row, the old one was the mistake.
        """
        confident = confidence >= self._race.min_road_confidence
        if len(center) < 2 or not self._remembers():
            return center if confident else center[:0]
        gaps, past_end = self._gaps_to_memory(center)
        other_lane = (gaps > OTHER_LANE_CM) & ~past_end
        other_lane[0] = gaps[0] > OTHER_LANE_CM
        self._disagreed = self._disagreed + 1 if other_lane.any() else 0
        if self._disagreed >= MAX_DISAGREED and confident:
            self._disagreed = 0
            self._path = self._path[:0]
            return center
        if not confident and gaps[:3].max() > AGREE_CM:
            return center[:0]
        return center[:int(other_lane.argmax())] if other_lane.any() else center

    def _is_trusted(self, estimate: LaneEstimate) -> bool:
        """Dashes too must be near the road seen a moment ago."""
        if self._from_road:
            return True
        if not super()._is_trusted(estimate):
            return False
        return not self._remembers() or \
            bool(self._gaps_to_memory(estimate.path[:3])[0].max() < AGREE_CM)

    def _remembers(self) -> bool:
        return len(self._path) >= 2 and \
            self._motion.time_s - self._seen_s <= self._config.memory_s

    def _gaps_to_memory(self, path: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """For each point: cm to the road seen a moment ago, and is it past the end of that."""
        old = _densify(self._path)
        away = np.linalg.norm(self._motion.pose.to_world(path)[:, None] - old[None], axis=2)
        return away.min(1), away.argmin(1) >= len(old) - 2

    def _remember(self, estimate: LaneEstimate) -> None:
        """Keep also what was seen farther ahead: in a bend it is soon out of view."""
        old = self._path
        super()._remember(estimate)
        if len(old):
            old = _densify(old)
            gaps = np.linalg.norm(old - self._path[-1], axis=1)
            nearest = int(gaps.argmin())
            if gaps[nearest] < JOIN_TOLERANCE_CM:
                self._path = np.vstack([self._path, old[nearest + 2:]])

    def _steer(self, time_s: float) -> tuple[float, float]:
        wheel, _ = super()._steer(time_s)
        if self.goal is None or self._line is None:
            self.plan = SpeedPlan()
            return WHEEL_STRAIGHT, 0.0
        here = self._motion.pose
        ahead = np.vstack([here.position(), self._line]) - here.position()
        # Far away the road is seen less exactly: good for steering early, not for speed.
        ahead = ahead[np.linalg.norm(ahead, axis=1) <= self._race.trusted_ahead_cm]
        path = np.column_stack([ahead @ here.forward(), ahead @ here.right()])
        self.plan = plan_speed(path, self._motion.speed_cm_s, self._car, self._race)
        return wheel, min(self.plan.target_pct, self._config.speed_pct)

    def _choose_goal(self, time_s: float) -> np.ndarray | None:
        """The road or the dashes seen now, then memory while it is fresh, then a solid line.

        LaneDriver prefers the solid line to memory. In the middle of a U-turn that line is
        often a wrong one, while the road seen a moment ago is still right.
        """
        goal = super()._choose_goal(time_s)
        if self.mode == "wall" and self._remembers():
            line = self._line
            remembered = self._goal(self._path, self._arrival_pose())
            if remembered is not None:
                self.mode = "memory"
                return remembered
            self._line = line
        if self.mode == "chain" and self._from_road:
            self.mode = "road"
        return goal

    def _arrival_pose(self) -> Pose:
        """Where the car will be when the wheels have turned: the later that is, the earlier
        the car starts to turn."""
        future = copy.deepcopy(self._motion)
        # In small steps, so that each command on its way acts from its own moment.
        ahead_s = self._car.command_latency_s + self._race.turn_early_s
        for _ in range(max(1, round(ahead_s / PREDICT_STEP_S))):
            future.step(ahead_s / max(1, round(ahead_s / PREDICT_STEP_S)) or 1e-6)
        return future.pose

    def _goal(self, path: np.ndarray, pose: Pose) -> np.ndarray | None:
        """Aim at the best line inside the lane instead of at the middle of the road."""
        self._line = None
        if len(path) < 2:
            return None
        delta = path - pose.position()
        local = np.column_stack([delta @ pose.forward(), delta @ pose.right()])
        bend_now = math.tan(self._motion.steer_rad) / self._car.wheelbase_cm
        line = find_line(local, bend_now, self._car, self.segmenter.half_lane_cm, self._race)
        if line is None:
            return None
        self._line = pose.to_world(line)
        return super()._goal(self._line, pose)


def find_line(road: np.ndarray, bend_now: float, car: CarConfig, half_lane_cm: float,
              race: RaceConfig) -> np.ndarray | None:
    """The best line this car can drive along the road, as (forward, right) points.

    It tries wheel positions step by step, like a chess player: from every place reached so
    far try every wheel position, and keep only the best few hundred. A line is bad if a corner
    of the car leaves the lane, a little bad if it is off the middle or moves the wheel a lot.
    """
    along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(road, axis=0), axis=1))]) \
        if len(road) else np.zeros(1)
    if along[-1] <= 0:
        return None
    left_cm = along[-1] - along[int(np.linalg.norm(road, axis=1).argmin())]
    steps = int(min(left_cm, MAX_LINE_CM) / STEP_CM)
    if steps < 1:
        return None
    off_road = _distance_map(road)
    corners = _corners(car)
    room = half_lane_cm - race.side_margin_cm
    limits = np.where(WHEEL_CHOICES > 0, math.radians(car.max_steer_right_deg),
                      math.radians(car.max_steer_left_deg))
    bends = np.tan(WHEEL_CHOICES * limits) / car.wheelbase_cm
    change_unit = np.abs(bends).max()

    places = np.zeros((1, 3))                  # forward, right, heading
    last_bend, cost = np.array([bend_now]), np.zeros(1)
    history: list[tuple[np.ndarray, np.ndarray]] = []
    for _ in range(steps):
        parent = np.repeat(np.arange(len(places)), len(bends))
        bend = np.tile(bends, len(places))
        old = places[parent]
        turn = bend * STEP_CM
        middle = old[:, 2] + turn / 2
        new = np.column_stack([old[:, 0] + STEP_CM * np.cos(middle),
                               old[:, 1] + STEP_CM * np.sin(middle), old[:, 2] + turn])
        over = np.maximum(0, _lookup(off_road, _body(new, corners)).max(1) - room)
        total = (cost[parent] + OUTSIDE_COST * over ** 2
                 + race.center_pull * _lookup(off_road, new[:, None, :2])[:, 0] ** 2
                 + WHEEL_CHANGE_COST * ((bend - last_bend[parent]) / change_unit) ** 2)
        best = np.argsort(total)
        cell = np.round(new[best] / SAME_PLACE).astype(np.int64) @ np.array([1, 1000, 1000000])
        best = best[np.sort(np.unique(cell, return_index=True)[1])[:KEEP_BEST]]
        places, last_bend, cost = new[best], bend[best], total[best]
        history.append((places, parent[best]))

    index, line = 0, []                        # the best is first
    for places, parent in reversed(history):
        line.append(places[index, :2])
        index = parent[index]
    return np.vstack([np.zeros(2), line[::-1]])


def _corners(car: CarConfig) -> np.ndarray:
    overhang, half = (car.length_cm - car.wheelbase_cm) / 2, car.width_cm / 2
    return np.array([(along, side) for along in (car.wheelbase_cm + overhang, -overhang)
                     for side in (-half, half)])


def _body(places: np.ndarray, corners: np.ndarray) -> np.ndarray:
    cos, sin = np.cos(places[:, 2:]), np.sin(places[:, 2:])
    return np.stack([places[:, :1] + cos * corners[:, 0] - sin * corners[:, 1],
                     places[:, 1:2] + sin * corners[:, 0] + cos * corners[:, 1]], axis=2)


def _distance_map(road: np.ndarray) -> np.ndarray:
    """For each floor cell around the car, cm to the middle of the road."""
    rows = round((MAP_BACK_CM + MAP_AHEAD_CM) * CELLS_PER_CM)
    columns = round(2 * MAP_SIDE_CM * CELLS_PER_CM)
    empty = np.full((rows, columns), 255, np.uint8)
    # Past the end of what is known, assume that the road goes straight on.
    last = road[-1] - road[max(0, len(road) - 4)]
    beyond = road[-1] + last / max(np.linalg.norm(last), 1e-6) * 10
    cells = (np.vstack([road, beyond]) + [MAP_BACK_CM, MAP_SIDE_CM]) * CELLS_PER_CM
    cv2.polylines(empty, [np.round(cells[:, ::-1]).astype(np.int32)], False, 0, 1)
    return cv2.distanceTransform(empty, cv2.DIST_L2, 5) / CELLS_PER_CM


def _lookup(distances: np.ndarray, points: np.ndarray) -> np.ndarray:
    rows = np.round((points[..., 0] + MAP_BACK_CM) * CELLS_PER_CM).astype(int)
    columns = np.round((points[..., 1] + MAP_SIDE_CM) * CELLS_PER_CM).astype(int)
    return distances[rows.clip(0, distances.shape[0] - 1),
                     columns.clip(0, distances.shape[1] - 1)]
