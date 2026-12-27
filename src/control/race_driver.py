"""Drives by camera only, as fast as the road ahead allows.

Like LaneDriver, with four changes:
1. It follows the middle of the road between the two black borders. Hand-drawn dashes are
   uneven, so they are used only when the borders are not clear.
2. It does not aim at the middle of the road, but at a line inside the lane that this car can
   really drive: before a tight bend it swings to the outside (find_line).
3. The speed comes from the road ahead (src/planning/speed_profile.py).
4. After one lap it knows the track (src/planning/lap_memory.py), so it knows the road beyond what
   the camera sees now, and also when the video is cut for a moment.
"""
from __future__ import annotations

import copy
import math
from dataclasses import replace

import cv2
import numpy as np

from src.control.lane_driver import DriverConfig, LaneDriver, _densify, _is_beside
from src.core.config import CameraConfig, CarConfig
from src.core.road import Road, SpeedPlan
from src.core.types import WHEEL_STRAIGHT, Pose
from src.perception.lane import CAR_NOSE, LaneEstimate
from src.perception.road import RoadSegmenter
from src.perception.speedometer import Speedometer
from src.planning.lap_memory import LapMemory
from src.planning.speed_profile import RaceConfig, plan_speed, speed_at
from src.sim.car import CarModel

AGREE_CM = 1.5                 # this near the road seen a moment ago, it is surely the same road
OTHER_LANE_CM = 3.0            # this far from it, it is another lane
PREDICT_STEP_S = 0.02
LEARN_FROM_CM = 12.0           # a shorter piece of road says little about how it bends
LEARNED_AHEAD_CM = 60.0        # how much of the last lap to add after the road seen now
MAX_DISAGREED = 3              # pictures in a row
INSIDE_CM = 3.0                # so near the middle of the road it knows, the car is surely on it
BESIDE_CAR_CM = 15             # before and after the car: the part of the known road that lies beside it
JOIN_TOLERANCE_CM = 1.5        # between the road seen now and the road seen before
JOIN_POINTS = 6                # they are joined at one of the last points of the road seen now
MAX_KINK = math.radians(45)    # where the two meet

# Searching for the line
STEP_CM = 2.0
WHEEL_CHOICES = np.linspace(-1, 1, 9)      # share of full lock, left to right
MAX_LINE_CM = 36.0
BACK_AFTER_CM, BACK_UNTIL_CM = 10.0, 18.0  # a car that is over the edge must be on the road between these
KEEP_BEST = 300                            # lines kept after each step
SAME_PLACE = np.array([0.5, 0.5, math.radians(5)])  # closer than this, keep only the better one
OUTSIDE_COST = 60.0                        # per cm squared over the edge
WHEEL_CHANGE_COST = 0.15
BEND_CM = 6.0                              # how much the road turns is measured over this length
# The map of distances from the middle of the road
CELLS_PER_CM = 5
MAP_BACK_CM, MAP_AHEAD_CM, MAP_SIDE_CM = 15.0, 50.0, 45.0


class MeasuredCar(CarModel):
    """Guesses the motion of the car with the speeds measured on the real one, if there are any."""

    def __init__(self, car: CarConfig, pose: Pose, race: RaceConfig) -> None:
        super().__init__(car, pose)
        self._race = race

    def use(self, car: CarConfig) -> None:
        self._config = car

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
        self._last_road = np.empty((0, 2))    # as remembered last, also when it is too old to steer by
        self.segmenter = RoadSegmenter(camera, config.lane_width_cm, config.min_ink)
        self.road = Road(np.zeros((1, 1), bool))
        self.plan = SpeedPlan()
        self._line: np.ndarray | None = None  # where the car wants to drive, on the floor
        self._blind_since_s: float | None = None
        self.lap = LapMemory()
        self._settings, self.speedometer = car, Speedometer()
        self._sure_cm = race.trusted_ahead_cm

    def _move_to(self, time_s: float) -> None:
        before = self._motion.pose.position()
        super()._move_to(time_s)
        self.lap.move(self._along_road(before, self._motion.pose.position()))

    def coast(self, time_s: float) -> tuple[float, float]:
        """Blind for more than a moment: slow down, the guess of where the car is gets worse."""
        if self._blind_since_s is None:
            self._blind_since_s = self._motion.time_s
        return super().coast(time_s)

    def decide(self, time_s: float, frame: np.ndarray) -> tuple[float, float]:
        self._blind_since_s = None
        return super().decide(time_s, frame)

    def _along_road(self, start: np.ndarray, end: np.ndarray) -> float:
        """How far along the middle of the road, in cm. The car itself may cut or swing wide."""
        moved = end - start
        if len(self._path) < 2:
            return float(moved @ self._motion.pose.forward())
        steps = np.diff(self._path, axis=0)
        lengths = np.maximum(np.linalg.norm(steps, axis=1), 1e-6)
        nearest = int(np.linalg.norm(self._path[:-1] + steps / 2 - end, axis=1).argmin())
        ahead = steps[nearest] / lengths[nearest]
        right = np.array([-ahead[1], ahead[0]])
        around = steps[max(0, nearest - 3):nearest + 4]
        heading = np.unwrap(np.arctan2(around[:, 1], around[:, 0]))
        bend = (heading[-1] - heading[0]) / max(lengths[max(0, nearest - 3):nearest + 4][1:].sum(),
                                                1.0)
        # Inside a bend, one centimeter of driving passes more than one of the middle line.
        inside = 1 - bend * float((end - self._path[nearest]) @ right)
        return float(moved @ ahead) / min(1.6, max(0.6, inside))

    def _look(self, frame: np.ndarray) -> LaneEstimate:
        """The middle of the segmented road. If that is not clear, the dashes."""
        view = self.view(frame)
        flat = view.warp(frame)
        known = self._last_road if len(self._path) < 2 else self._path
        known = self._motion.pose.to_local(known) if len(known) >= 2 else None
        inside = self._remembers() and np.linalg.norm(_densify(known) - CAR_NOSE, axis=1).min() < INSIDE_CM
        self.road = self.segmenter.segment(flat, view, known, inside)
        self._measure_speed()
        if self.road.beside:
            center = self._if_ours(self.road, known)
        else:
            center = self._believable(self.road.center, self.road.confidence)
        self._from_road = len(center) >= 2
        if self._from_road:
            return LaneEstimate(center, confidence=self.road.confidence, beside=self.road.beside)
        return self._detector.detect_flat(flat)

    def _if_ours(self, road: Road, known: np.ndarray | None) -> np.ndarray:
        """The middle of a road that lies behind a border, if it is the one that the car left.

        The next lane is a whole lane away from ours. So if this one is nearer, the car is outside, and the
        memory, which can be some cm wrong, starts again from what is seen.
        """
        if known is None or not road.found or road.confidence < self._race.min_road_confidence:
            return road.center[:0]
        # Only beside the car: after a U-turn our own road is the lane next to us.
        known, nearest = _densify(known), road.center[_nearest_first(road.center)[:5]]
        here = _nearest_first(known)[0]
        near = known[max(0, here - BESIDE_CAR_CM):here + BESIDE_CAR_CM]
        if np.linalg.norm(nearest[:, None] - near[None], axis=2).min() > self.segmenter.half_lane_cm:
            return road.center[:0]
        self._disagreed, self._path = 0, self._path[:0]
        return road.center

    def _measure_speed(self) -> None:
        """Without speeds measured by a person, correct max_speed_cm_s while driving."""
        thought = self._motion.pose
        self._motion.pose = self.speedometer.see(self._motion.time_s, self.segmenter.ink,
                                                 self.segmenter.floor, self.road.mask, thought)
        self.lap.move(self._along_road(thought.position(), self._motion.pose.position()))
        top_cm_s = self._settings.max_speed_cm_s * self.speedometer.share
        if top_cm_s != self._car.max_speed_cm_s and not self._race.measured_speeds:
            self._car = replace(self._car, max_speed_cm_s=top_cm_s)
            self._motion.use(self._car)

    def _believable(self, center: np.ndarray, confidence: float) -> np.ndarray:
        """The part of the seen road to believe.

        Sometimes the lane next to ours is found, or the path crosses into it, with a fair
        confidence too. So the road is cut where it leaves the one seen a moment ago. It can also
        start beside our road and only then join it: that start is cut off, or we would forget the
        road beside the car. If the two disagree for several pictures in a row, the old one was the
        mistake.
        """
        confident = confidence >= self._race.min_road_confidence
        if len(center) < 2 or not self._remembers():
            return center if confident else center[:0]
        gaps, past_end = self._gaps_to_memory(center)
        other_lane = (gaps > OTHER_LANE_CM) & ~past_end
        other_lane[0] = gaps[0] > OTHER_LANE_CM
        joins = int((gaps < AGREE_CM).argmax())       # 0 also if it never joins
        self._disagreed = self._disagreed + 1 if joins or other_lane.any() else 0
        if self._disagreed >= MAX_DISAGREED and confident:
            self._disagreed = 0
            self._path = self._path[:0]
            return center
        center, gaps, other_lane = center[joins:], gaps[joins:], other_lane[joins:]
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
            self._path = _add_what_follows(self._path, _densify(old))
        self._use_last_lap(estimate)
        self._last_road = self._path

    def stand_still(self, time_s: float) -> None:
        super().stand_still(time_s)
        self._last_road = self._path          # a person may move the car now, so it knows no road

    def _use_last_lap(self, estimate: LaneEstimate) -> None:
        """After the road seen now, put the road that was there one lap ago."""
        self._sure_cm = self._race.trusted_ahead_cm
        if not self._from_road or estimate.confidence < self._race.min_road_confidence \
                or _length(estimate.path) < LEARN_FROM_CM:
            return
        self.lap.see(estimate.path, estimate.confidence)
        learned = self.lap.ahead(estimate.path, LEARNED_AHEAD_CM)
        if len(learned):
            seen_end = self._motion.pose.to_world(estimate.path[-1:])[0]
            until = int(np.linalg.norm(self._path - seen_end, axis=1).argmin()) + 1
            self._path = np.vstack([self._path[:until], self._motion.pose.to_world(learned)])
            self._sure_cm = self._race.learned_ahead_cm

    def _steer(self, time_s: float) -> tuple[float, float]:
        wheel, _ = super()._steer(time_s)
        if self.goal is None or self._line is None:
            self.plan = SpeedPlan()
            return WHEEL_STRAIGHT, 0.0
        here = self._motion.pose
        ahead = np.vstack([here.position(), self._line]) - here.position()
        # Far away the road is seen less exactly: good for steering early, not for speed.
        ahead = ahead[np.linalg.norm(ahead, axis=1) <= self._sure_cm]
        path = np.column_stack([ahead @ here.forward(), ahead @ here.right()])
        self.plan = plan_speed(path, self._motion.speed_cm_s, self._car, self._race)
        speed = min(self.plan.target_pct, self._config.speed_pct)
        if self._blind_since_s is not None \
                and time_s - self._blind_since_s > self._race.blind_full_speed_s:
            speed = min(speed, self._race.blind_pct)
        return wheel, speed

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

    def way_over_the_edge(self) -> tuple[float, float]:
        if self._line is None or len(self._line) < 2 or len(self._path) < 2:
            return math.inf, math.inf
        steps = np.diff(self._line, axis=0)
        places = np.column_stack([self._line[1:], np.arctan2(steps[:, 1], steps[:, 0])])
        distance = np.linalg.norm(_body(places, _corners(self._car))[:, :, None]
                                  - _densify(self._path), axis=3)
        over, known = np.maximum(0.0, distance.min(2) - self.segmenter.half_lane_cm), _is_beside(distance)
        along = np.cumsum(np.linalg.norm(steps, axis=1))
        soon = (along > BACK_AFTER_CM) & (along < BACK_UNTIL_CM)
        later_cm = over[soon].max() if soon.any() and known[soon].all() else math.inf
        return float(np.where(known, over, 0.0).max()), float(later_cm)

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


def _nearest_first(path: np.ndarray) -> np.ndarray:
    return np.linalg.norm(path - CAR_NOSE, axis=1).argsort()


def find_line(road: np.ndarray, bend_now: float, car: CarConfig, half_lane_cm: float,
              race: RaceConfig) -> np.ndarray | None:
    """The best line this car can drive along the road, as (forward, right) points.

    It tries wheel positions step by step, like a chess player: from every place reached so
    far try every wheel position, and keep only the best few hundred. A line is bad if a corner
    of the car leaves the lane, a little bad if it is off the middle or moves the wheel a lot.

    It is also a little bad to turn more or less than the road itself (race.gentle). So a small mistake
    is corrected slowly, and only a car that is about to leave the lane turns hard.
    """
    along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(road, axis=0), axis=1))]) \
        if len(road) else np.zeros(1)
    if along[-1] <= 0:
        return None
    start_cm = along[int(np.linalg.norm(road, axis=1).argmin())]
    left_cm = along[-1] - start_cm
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
    road_bends = np.clip(_bends_of(road, along, start_cm + STEP_CM * (np.arange(steps) + 0.5)),
                         bends.min(), bends.max())

    places = np.zeros((1, 3))                  # forward, right, heading
    last_bend, cost = np.array([bend_now]), np.zeros(1)
    history: list[tuple[np.ndarray, np.ndarray]] = []
    for road_bend in road_bends:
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
                 + race.gentle * ((bend - road_bend) / change_unit) ** 2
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


def _bends_of(road: np.ndarray, along: np.ndarray, places_cm: np.ndarray) -> np.ndarray:
    """How much the road turns at these places along it, in radians per centimeter."""
    steps = np.diff(road, axis=0)
    heading, middle = np.unwrap(np.arctan2(steps[:, 1], steps[:, 0])), (along[1:] + along[:-1]) / 2
    before, after = (np.interp(places_cm + side * BEND_CM / 2, middle, heading) for side in (-1, 1))
    return (after - before) / BEND_CM


def _add_what_follows(road: np.ndarray, old: np.ndarray) -> np.ndarray:
    """Add to the road seen now what was seen farther ahead before.

    The end of a road is at the edge of the picture, so it is often a little wrong. The same place
    was seen better a moment ago, when it was in the middle of the picture. So the two are joined
    where they meet best, also if that cuts off the last centimeters of what is seen now.
    """
    end = road[-JOIN_POINTS:]
    gaps = np.linalg.norm(end[:, None] - old[None], axis=2)
    i, nearest = np.unravel_index(gaps.argmin(), gaps.shape)
    seen, beyond = road[:len(road) - len(end) + i + 1], old[nearest + 2:]
    if gaps[i, nearest] < JOIN_TOLERANCE_CM and _length(beyond) > _length(end[i:]) \
            and _goes_on(seen, beyond):
        return np.vstack([seen, beyond])
    return road


def _goes_on(road: np.ndarray, beyond: np.ndarray) -> bool:
    """Does the road go on without a kink?"""
    if len(road) < 3 or len(beyond) < 2:
        return False
    before, after = road[-1] - road[-3], beyond[min(3, len(beyond) - 1)] - road[-1]
    turn = math.atan2(after[1], after[0]) - math.atan2(before[1], before[0])
    return abs((turn + math.pi) % (2 * math.pi) - math.pi) < MAX_KINK


def _length(path: np.ndarray) -> float:
    return float(np.linalg.norm(np.diff(path, axis=0), axis=1).sum())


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
    # The limit matters only when no part of the road is on the map: then it would be endless.
    return np.minimum(cv2.distanceTransform(empty, cv2.DIST_L2, 5) / CELLS_PER_CM, MAP_SIDE_CM)


def _lookup(distances: np.ndarray, points: np.ndarray) -> np.ndarray:
    rows = np.round((points[..., 0] + MAP_BACK_CM) * CELLS_PER_CM).astype(int)
    columns = np.round((points[..., 1] + MAP_SIDE_CM) * CELLS_PER_CM).astype(int)
    return distances[rows.clip(0, distances.shape[0] - 1),
                     columns.clip(0, distances.shape[1] - 1)]
