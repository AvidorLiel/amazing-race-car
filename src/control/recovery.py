"""Getting back on the road: notice that we left it, stop, back up, and try again.

drive -> brake -> reverse -> settle -> drive

A wheel a little over the line is no reason to stop if the car sees the road and points along it, or
if the way ahead leads back onto the road: driving on brings it back sooner. After braking the car looks
again while it stands, and if one of these is true after all, it drives on.
Backing up is half "the way we came" and half a three-point turn, with the front wheels turned
the other way: the car comes back, and at the same time turns its nose along the road.
It is the last resort: there is no camera at the back, and the road runs 2 to 4 cm from the edge of the
board. Our car fell off it backwards three times. So the number of tries is limited, and the car never
backs up farther than max_back_cm behind the farthest place it reached, however often it tries.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import yaml

from src.control.lane_driver import LaneDriver, _densify, _is_beside
from src.control.pure_pursuit import wheel_toward
from src.control.race_driver import RaceDriver
from src.core.config import build_section
from src.core.types import WHEEL_STRAIGHT
from src.perception.lane import LaneEstimate

FULL_LOCK_ERROR = math.radians(20)  # this far off the road's direction: turn the wheel fully
JOIN_CM = 2.0                       # between the road seen now and the road seen before
TRAIL_STEP_CM, TRAIL_CM = 1.0, 45.0  # how the way we came is remembered
BACK_AIM_CM = 7.0                    # when backing up, steer to a point of it this far behind
BEHIND_CM, MIN_AHEAD_CM = 3, 5         # which known road to compare a new one to
KEEP_ROAD_CM = 30.0                  # known road to remember behind the car
MAX_BACK_TO_NOSE_CM = 8.0           # a road that starts farther ahead says little about here
STILL_CM_S = 2.0
WORSE_CM = 0.7                      # this much further over the edge than before is a new mistake
BACK_ON_ROAD_CM = 0.5               # so little over the edge counts as back on the road
EASY_WHEEL = (12.0, 88.0)           # a goal that needs more than this is too hard to reach


@dataclass(frozen=True)
class RecoveryConfig:
    reverse_pct: float
    lost_s: float
    pause_s: float
    min_back_cm: float
    max_back_cm: float
    max_tries: int
    fresh_start_cm: float
    aligned_deg: float
    other_lane_cm: float

    def __post_init__(self) -> None:
        if not 0 < self.reverse_pct <= 100 or self.max_tries < 0 \
                or not 0 < self.min_back_cm <= self.max_back_cm:
            raise ValueError("recovery needs 0 < reverse_pct <= 100, max_tries >= 0 and "
                             "0 < min_back_cm <= max_back_cm")


def load_recovery_config(path: str | Path) -> RecoveryConfig:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return build_section(RecoveryConfig, "recovery", raw.get("recovery"))


class Recovery:
    """Adds the above to a driver: class SafeDriver(Recovery, LaneDriver).

    Uses only what the camera saw and the driver's own guess of how the car moved.
    """

    def __init__(self, *args: object, recovery: RecoveryConfig) -> None:
        super().__init__(*args)
        self._rules = recovery
        self._phase = "drive"
        self._since_s = 0.0        # when this phase started
        self._fine_s = 0.0         # the last moment with nothing wrong
        self._last_place = np.zeros(2)
        self._backed_cm = self._forward_cm = 0.0
        self._behind_cm = 0.0      # how far back we are from the farthest place we reached
        self._tries = 0
        self._moved = False
        self._allowed_cm = 0.0     # after a try the car may still be this far over the edge
        self._trail: list[np.ndarray] = []  # where the car drove, newest last

    # Seeing: do not jump to the lane next to ours

    def _look(self, frame: np.ndarray) -> LaneEstimate:
        starting_over = self._phase == "settle" or \
            (self._phase == "brake" and abs(self._motion.speed_cm_s) < STILL_CM_S)
        if starting_over:  # standing still: believe the eyes, not the guess of how we moved
            self._seen_s, known, self._path = -math.inf, self._path, np.empty((0, 2))
        estimate = super()._look(frame)
        if starting_over:
            clear = estimate.found and estimate.confidence >= self._config.min_confidence \
                and not estimate.beside and abs(estimate.path[0][1]) < self._config.lane_width_cm / 2
            if not clear:
                self._path = known
            return estimate
        if estimate.found and not estimate.beside and self._is_other_road(estimate.path):
            estimate = replace(estimate, path=np.empty((0, 2)), dashes=(), confidence=0.0)
        if estimate.wall_path is not None and self._is_other_road(estimate.wall_path):
            estimate = replace(estimate, wall_path=None)
        return estimate

    def _is_trusted(self, estimate: LaneEstimate) -> bool:
        return estimate.found and super()._is_trusted(estimate)

    def _remember(self, estimate: LaneEstimate) -> None:
        """Keep more of the road behind the car: it is needed after backing up."""
        old = _densify(self._path) if len(self._path) >= 2 else None
        super()._remember(estimate)
        if old is None:
            return
        gaps = np.linalg.norm(old - self._path[0], axis=1)
        join = int(gaps.argmin())
        if gaps[join] < JOIN_CM and join > 0:
            self._path = np.vstack([old[max(0, join - round(KEEP_ROAD_CM)):join], self._path])

    def _is_other_road(self, path: np.ndarray) -> bool:
        if len(self._path) < 2 or len(path) < 2:
            return False
        start = self._motion.pose.to_world(path[:3])
        road = _densify(self._path)
        # Only the road from the car on. After a U-turn the road behind lies beside us.
        here = int(np.linalg.norm(road - self._motion.pose.position(), axis=1).argmin())
        if here > len(road) - MIN_AHEAD_CM:
            return False  # we drove past all we knew, so there is nothing to compare to
        road = road[max(0, here - BEHIND_CM):]
        distance = np.linalg.norm(start[:, None] - road[None], axis=2)
        beside = _is_beside(distance)
        return bool(beside.any() and distance.min(1)[beside].min() > self._rules.other_lane_cm)

    # Driving

    def coast(self, time_s: float) -> tuple[float, float]:
        """Without pictures: never back up, and not seeing the road is not a mistake."""
        self._fine_s = max(self._fine_s, time_s)
        if self._phase == "drive":
            return super().coast(time_s)
        self._move_to(time_s)
        self._since_s = max(self._since_s, time_s - self._rules.pause_s / 2)
        self._motion.command(WHEEL_STRAIGHT, 0.0)
        return WHEEL_STRAIGHT, 0.0

    def stand_still(self, time_s: float) -> None:
        super().stand_still(time_s)
        self._moved = False        # not seeing the road yet is not a mistake
        if self._phase != "gave up":
            self._phase = "drive"

    def _steer(self, time_s: float) -> tuple[float, float]:
        wheel, speed = super()._steer(time_s)
        pose = self._motion.pose
        moved_cm = float((pose.position() - self._last_place) @ pose.forward())
        self._last_place = pose.position()
        if self._phase == "drive":
            return self._drive(time_s, wheel, speed, moved_cm)
        if self._phase == "gave up":
            self.mode = "lost"
            return WHEEL_STRAIGHT, 0.0
        waited = time_s - self._since_s >= self._rules.pause_s \
            and abs(self._motion.speed_cm_s) < STILL_CM_S
        if self._phase == "brake" and waited:
            # Only once at the same place, or it would stop here again and again.
            if self._tries == 1 and (self._gets_back(time_s) or self._can_go_on(time_s, wheel)):
                self._go_on(time_s)
                return wheel, min(speed, self._rules.reverse_pct)
            self._enter("reverse", time_s)
        elif self._phase == "settle" and waited:
            self._go_on(time_s)
            return wheel, min(speed, self._rules.reverse_pct)
        elif self._phase == "reverse":
            self._backed_cm -= moved_cm
            self._behind_cm -= moved_cm
            enough = self._backed_cm >= self._rules.min_back_cm and self._can_go_on(time_s, wheel)
            if enough or self._behind_cm >= self._rules.max_back_cm:
                self._enter("settle", time_s)
        self.mode = self._phase
        if self._phase == "reverse":
            return self._reverse_wheel(), -self._rules.reverse_pct
        return (WHEEL_STRAIGHT if self._phase == "brake" else wheel), 0.0

    def _drive(self, time_s: float, wheel: float, speed: float,
               moved_cm: float) -> tuple[float, float]:
        self._moved = self._moved or speed > 0
        here = self._motion.pose.position()
        if not self._trail or np.linalg.norm(here - self._trail[-1]) >= TRAIL_STEP_CM:
            self._trail = [*self._trail, here][-round(TRAIL_CM / TRAIL_STEP_CM):]
        self._forward_cm += moved_cm
        self._behind_cm = max(0.0, self._behind_cm - moved_cm)
        if self._forward_cm > self._rules.fresh_start_cm:
            self._tries = 0
        over_cm = self.over_the_edge()
        self._allowed_cm = min(self._allowed_cm, over_cm + WORSE_CM)
        if not self._moved or (self.goal is not None and
                               (over_cm <= self._allowed_cm or self._is_aligned(time_s, wheel)
                                or self._gets_back(time_s))):
            self._fine_s = time_s
        if time_s - self._fine_s < self._rules.lost_s:
            if self._tries or over_cm > 0:  # careful until the bad place is behind us
                speed = min(speed, self._rules.reverse_pct)
            return wheel, speed
        if self._tries >= self._rules.max_tries or len(self._path) < 2:
            self._enter("gave up", time_s)
            self.mode = "lost"
        else:
            self._tries += 1
            self._backed_cm = self._forward_cm = 0.0
            self._enter("brake", time_s)
            self.mode = "brake"
        return WHEEL_STRAIGHT, 0.0

    def _enter(self, phase: str, time_s: float) -> None:
        self._phase, self._since_s = phase, time_s

    def _go_on(self, time_s: float) -> None:
        """Drive again. Still being over the edge is no new mistake, as long as it does not get worse."""
        self._enter("drive", time_s)
        self._fine_s = time_s
        self._allowed_cm = self.over_the_edge() + WORSE_CM

    def is_outside(self) -> bool:
        return self.over_the_edge() > 0

    def over_the_edge(self) -> float:
        """How far a front corner or the back of the car is over the edge of the road, in cm.

        The road beside the car is out of view, so this is by memory. But the memory depends on a
        guess of how the car moved, so what the camera sees right in front of the car wins.
        """
        if len(self._path) < 2 or self._sees_itself_inside():
            return 0.0
        car, road = self._car, _densify(self._path)
        nose = car.wheelbase_cm + (car.length_cm - car.wheelbase_cm) / 2
        half = car.width_cm / 2
        corners = self._motion.pose.to_world(np.array([[nose, -half], [nose, half], [0, 0]]))
        distance = np.linalg.norm(corners[:, None] - road[None], axis=2)
        over_cm = distance.min(1) - self._config.lane_width_cm / 2
        return float(max(0.0, over_cm[_is_beside(distance)].max(initial=0.0)))

    def _sees_itself_inside(self) -> bool:
        """Does the road seen in this picture, drawn straight back, lead to the nose of the car?"""
        road, car = self.estimate.path, self._car
        if len(road) < 2 or self.estimate.beside \
                or self.estimate.confidence < self._config.min_confidence:
            return False
        ahead = road[min(3, len(road) - 1)] - road[0]
        back_cm = road[0][0] - car.wheelbase_cm - (car.length_cm - car.wheelbase_cm) / 2
        if ahead[0] <= abs(ahead[1]) or back_cm > MAX_BACK_TO_NOSE_CM:
            return False
        side_cm = road[0][1] - ahead[1] / ahead[0] * back_cm
        return bool(abs(side_cm) + car.width_cm / 2 < self._config.lane_width_cm / 2)

    def _can_go_on(self, time_s: float, wheel: float) -> bool:
        return self.goal is not None and not self.is_outside() and self._is_aligned(time_s, wheel)

    def _gets_back(self, time_s: float) -> bool:
        """Does the way ahead lead back onto the road, without getting farther off it first?"""
        if self.goal is None or self._seen_s != time_s:
            return False
        most_cm, later_cm = self.way_over_the_edge()
        return later_cm < BACK_ON_ROAD_CM and most_cm < self.over_the_edge() + WORSE_CM

    def _is_aligned(self, time_s: float, wheel: float) -> bool:
        """Does the car see the road right now, and point along it?"""
        return (self._seen_s == time_s and len(self._path) >= 2
                and abs(self._direction_error()) < math.radians(self._rules.aligned_deg)
                and EASY_WHEEL[0] < wheel < EASY_WHEEL[1])

    def _direction_error(self) -> float:
        """How much the car must turn right to point along the road a little ahead of it."""
        road, pose = _densify(self._path), self._motion.pose
        nearest = int(np.linalg.norm(road - pose.position(), axis=1).argmin())
        ahead = min(len(road) - 2, nearest + round(self._config.lookahead_cm))
        step = road[ahead + 1] - road[ahead]
        error = math.atan2(step[1], step[0]) - pose.heading
        return (error + math.pi) % (2 * math.pi) - math.pi

    def _reverse_wheel(self) -> float:
        """Half: back along the way we came. Half: turn the nose along the road."""
        pose = self._motion.pose
        while len(self._trail) > 1 and \
                np.linalg.norm(self._trail[-1] - pose.position()) < BACK_AIM_CM:
            self._trail.pop()
        behind = pose.to_local(self._trail[-1][None])[0]
        same_way = wheel_toward(float(behind[0]), float(behind[1]), self._car.wheelbase_cm,
                                self._car.max_steer_left_deg, self._car.max_steer_right_deg)
        share = max(-1.0, min(1.0, -self._direction_error() / FULL_LOCK_ERROR))
        return (same_way + WHEEL_STRAIGHT * (1 + share)) / 2


class SafeLaneDriver(Recovery, LaneDriver):
    """Follows the dashes, and gets back on the road."""


class SafeRaceDriver(Recovery, RaceDriver):
    """Follows the road between the borders, and gets back on it."""
