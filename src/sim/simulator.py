"""The simulator: gives camera frames and takes commands, like the real car."""
from __future__ import annotations

import threading
from dataclasses import replace

import cv2
import numpy as np

from src.core.config import SimConfig
from src.core.obstacle import Color, Obstacle
from src.core.types import WHEEL_STRAIGHT, Pose, SimState
from src.sim.camera import GroundCamera
from src.sim.car import TIME_EPS, CarModel
from src.sim.track import Track

SHEET_PX_PER_CM = 20.0
PHYSICS_STEPS_PER_FRAME = 8
PROGRESS_SEARCH_CM = 10.0
# Driving onto a ramp faster than its limit costs this share of the speed (FR-SIM4).
RAMP_BUMP_SHARE = 0.7


class PlacementError(ValueError):
    """The obstacle breaks a placement rule. The message says which one."""


class Simulator:
    """Implements FrameSource, Actuator and SimWorld.

    Time is simulated: each read() moves the world by one camera frame, so the
    same config, track, obstacles and commands always give the same run.
    """

    def __init__(self, config: SimConfig, track: Track, sheet: np.ndarray | None = None) -> None:
        """sheet: the track from above at SHEET_PX_PER_CM, if it should not look perfect."""
        self.config = self._config = config
        self._track = track
        self._camera = GroundCamera(config.camera)
        self._sheet = track.render(SHEET_PX_PER_CM) if sheet is None else sheet
        self._small_sheets: dict[float, np.ndarray] = {}  # for top_view: shrinking takes time
        self._obstacles: dict[str, Obstacle] = {}
        self._next_id = 1
        self._editing = threading.Lock()  # the editor may run on another thread
        self.reset()

    def reset(self) -> None:
        """Back to the start line. Obstacles stay where they are."""
        start = self._track.centerline[0]
        pose = Pose(float(start[0]), float(start[1]), float(self._track.headings[0]))
        self._car = CarModel(self._config.car, pose)
        self._rng = np.random.default_rng(self._config.image.seed)
        self._index = 0
        self._progress_steps = 0
        self._over: set[str] = set()

    def fps(self) -> float:
        return self._config.camera.fps

    def send(self, wheel_pct: float, speed_pct: float) -> None:
        self._car.command(wheel_pct, speed_pct)

    def stop(self) -> None:
        self.send(WHEEL_STRAIGHT, 0.0)

    def read(self) -> tuple[float, np.ndarray]:
        self.advance()
        return self._car.time_s, self.look(self._car.pose)

    def look(self, pose: Pose) -> np.ndarray:
        """What the camera sees when the car is there."""
        frame = self._camera.render(self._sheet, SHEET_PX_PER_CM, pose)
        self._camera.draw_obstacles(frame, pose, self.obstacles.values())
        return self._degrade(frame)

    def advance(self) -> None:
        """Move one frame forward without drawing it (for fast scoring)."""
        dt = 1.0 / self.fps() / PHYSICS_STEPS_PER_FRAME
        for _ in range(PHYSICS_STEPS_PER_FRAME):
            self._step(dt)

    def move_to(self, time_s: float) -> None:
        """Move on to this moment, also in the middle of a frame."""
        dt = 1.0 / self.fps() / PHYSICS_STEPS_PER_FRAME
        while time_s - self._car.time_s > TIME_EPS:
            self._step(min(dt, time_s - self._car.time_s))

    def _step(self, dt: float) -> None:
        self._car.step(dt)
        self._update_progress()
        self._drive_over()

    @property
    def obstacles(self) -> dict[str, Obstacle]:
        """A copy, by id. For the editor and for scoring: the driver must never read it."""
        return dict(self._obstacles)

    def add_obstacle(self, obstacle: Obstacle) -> str:
        """Place it, turned along the road. It is in the next frame."""
        step = self._track.nearest_step(np.array([obstacle.x, obstacle.y]))
        obstacle = replace(obstacle, heading=float(self._track.headings[step]))
        self._check_placement(obstacle, step)
        with self._editing:
            obstacle_id = f"{obstacle.kind}-{self._next_id}"
            self._next_id += 1
            # A new dict each time, so a frame being drawn never sees a half-made change.
            self._obstacles = {**self._obstacles, obstacle_id: obstacle}
        return obstacle_id

    def remove_obstacle(self, obstacle_id: str) -> None:
        with self._editing:
            if obstacle_id not in self._obstacles:
                raise KeyError(f"no obstacle called '{obstacle_id}'")
            self._obstacles = {k: o for k, o in self._obstacles.items() if k != obstacle_id}

    def clear_obstacles(self) -> None:
        with self._editing:
            self._obstacles = {}

    def ground_truth(self) -> SimState:
        offsets = [self._offset(corner) for corner in self._corners()]
        progress = self._progress_steps * self._track.step_cm
        return SimState(
            time_s=self._car.time_s, pose=self._car.pose, speed_cm_s=self._car.speed_cm_s,
            progress_cm=progress, lateral_offset_cm=self._offset(self._car.pose.position()),
            laps=max(0, self._progress_steps // len(self._track.centerline)),
            lane_exit=self._is_outside(offsets),
            collision=any(o.blocks_path() and self._touches(o)
                          for o in self._obstacles.values()))

    def _is_outside(self, offsets: list[float]) -> bool:
        if self._track.outer_cm:
            return not self._track.is_on_road(np.array(self._corners())).all()
        return max(map(abs, offsets)) > self._track.lane_width_cm / 2

    def top_view(self, px_per_cm: float = 7.0) -> np.ndarray:
        """Sheet from above with the car drawn on it, for people to look at."""
        if px_per_cm not in self._small_sheets:
            scale = px_per_cm / SHEET_PX_PER_CM
            self._small_sheets[px_per_cm] = cv2.resize(self._sheet, None, fx=scale, fy=scale,
                                                       interpolation=cv2.INTER_AREA)
        view = self._small_sheets[px_per_cm].copy()
        painter = _TopCanvas(view, px_per_cm)
        for obstacle in self.obstacles.values():
            obstacle.render(painter)
        body = np.round(np.array(self._corners()) * px_per_cm).astype(np.int32)
        cv2.fillPoly(view, [body], (0, 190, 255))
        cv2.line(view, tuple(map(int, body[0])), tuple(map(int, body[1])), (200, 60, 0), 2)
        return view

    def _corners(self) -> list[np.ndarray]:
        """Front-left, front-right, rear-right, rear-left corners of the car body."""
        car, pose = self._config.car, self._car.pose
        overhang = (car.length_cm - car.wheelbase_cm) / 2
        half = car.width_cm / 2
        return [pose.position() + pose.forward() * along + pose.right() * side
                for along, side in ((car.wheelbase_cm + overhang, -half),
                                    (car.wheelbase_cm + overhang, half),
                                    (-overhang, half), (-overhang, -half))]

    def _check_placement(self, obstacle: Obstacle, step: int) -> None:
        rules, car = self._config.placement, self._config.car
        half_lane = self._track.lane_width_cm / 2
        widest = 2 * half_lane * rules.max_width_share
        if obstacle.w > widest:
            raise PlacementError(f"too wide: {obstacle.w:.1f} cm, at most {widest:.1f} cm")
        side = np.linalg.norm(self._track.centerline[step] - (obstacle.x, obstacle.y))
        if side > half_lane + obstacle.w / 2:
            return  # Off the road, so it cannot get in the car's way.
        n = len(self._track.centerline)
        overhang = (car.length_cm - car.wheelbase_cm) / 2
        ahead = ((step - self._index) % n) * self._track.step_cm - obstacle.h / 2
        behind = ((self._index - step) % n) * self._track.step_cm - obstacle.h / 2
        if ahead - car.wheelbase_cm - overhang < rules.min_gap_ahead_cm or behind < overhang:
            raise PlacementError("too close to the car: leave at least "
                                 f"{rules.min_gap_ahead_cm:.0f} cm in front of it")

    def _touches(self, obstacle: Obstacle) -> bool:
        area, _ = cv2.intersectConvexConvex(np.array(self._corners(), np.float32),
                                            obstacle.footprint().astype(np.float32))
        return area > 0

    def _drive_over(self) -> None:
        """Hitting a ramp too fast costs speed, once per crossing."""
        obstacles = self._obstacles  # one version, even if the editor changes it meanwhile
        over = {k for k, o in obstacles.items()
                if o.speed_limit() is not None and self._touches(o)}
        for obstacle_id in over - self._over:
            limit = self._car.target_speed(obstacles[obstacle_id].speed_limit())
            if self._car.speed_cm_s > limit * 1.05:
                self._car.lose_speed(RAMP_BUMP_SHARE)
        self._over = over

    def _nearby(self, point: np.ndarray) -> int:
        """Nearest center-line step, searched only around the car's own place, so a
        neighboring lane is never mistaken for the current one."""
        n = len(self._track.centerline)
        reach = round(PROGRESS_SEARCH_CM / self._track.step_cm)
        shifts = np.arange(-reach, reach + 1)
        points = self._track.centerline[(self._index + shifts) % n]
        return int(shifts[np.argmin(np.linalg.norm(points - point, axis=1))])

    def _update_progress(self) -> None:
        shift = self._nearby(self._car.pose.position())
        self._index = (self._index + shift) % len(self._track.centerline)
        self._progress_steps += shift

    def _offset(self, point: np.ndarray) -> float:
        """Signed distance from the center line, positive to the right."""
        i = (self._index + self._nearby(point)) % len(self._track.centerline)
        delta = point - self._track.centerline[i]
        heading = self._track.headings[i]
        side = -np.sin(heading) * delta[0] + np.cos(heading) * delta[1]
        return float(np.copysign(np.linalg.norm(delta), side))

    def _degrade(self, frame: np.ndarray) -> np.ndarray:
        image = self._config.image
        if image.blur_px > 1:
            kernel = image.blur_px | 1
            frame = cv2.GaussianBlur(frame, (kernel, kernel), 0)
        if image.brightness != 1.0:
            frame = cv2.convertScaleAbs(frame, alpha=image.brightness)
        if image.noise_std > 0:
            noise = self._rng.standard_normal(frame.shape[:2], np.float32) * image.noise_std
            frame = cv2.add(frame, cv2.merge([noise] * 3), dtype=cv2.CV_8U)
        return frame


class _TopCanvas:
    """Paints obstacles on the view from above, ignoring their height."""

    def __init__(self, image: np.ndarray, px_per_cm: float) -> None:
        self._image, self._px_per_cm = image, px_per_cm

    def face(self, corners: np.ndarray, color: Color) -> None:
        cv2.fillConvexPoly(self._image, np.round(corners[:, :2] * self._px_per_cm).astype(np.int32),
                           color, cv2.LINE_AA)
