"""Finds the dashed center line of the lane the car is in."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import cv2
import numpy as np

from src.core.config import CameraConfig
from src.perception.bev import PX_PER_CM, BirdsEyeView
from src.perception.ink import MIN_INK, find_ink

DASH_LENGTH_CM = (0.9, 5.5)
MAX_DASH_WIDTH_CM = 1.5
MIN_ELONGATION = 1.3
LINK_CM = (1.5, 10.0)
MAX_BEND = math.radians(50)
MAX_JUMP = math.radians(20)
MAX_SEED_SIDE_CM = 12.0
CAR_NOSE = np.array([5.5, 0.0])
RAY_ANGLES = np.radians(np.arange(-48, 49, 2))
RAY_LENGTHS_CM = np.arange(3.0, 30.0, 0.1)
MAX_WALL_GAP_CM = 5.0
CONFIDENT_DASHES = 2
ACROSS = 0.7                   # cosine: a dash more than about 45 degrees off straight ahead
COVER_MARGIN_PX = 4


@dataclass(frozen=True)
class Dash:
    center: np.ndarray
    direction: np.ndarray
    length_cm: float


@dataclass(frozen=True)
class LaneEstimate:
    """path: (forward, right) points in cm from the rear axle, nearest first."""

    path: np.ndarray
    dashes: tuple[Dash, ...] = ()
    candidates: tuple[Dash, ...] = ()
    dark_lines: bool = True
    confidence: float = 0.0
    # Same kind of path, guessed from a solid line. Set when dashes are not enough.
    wall_path: np.ndarray | None = None
    beside: bool = False           # the car is not on this road: a border lies between them

    @property
    def found(self) -> bool:
        return len(self.path) >= 2

    @property
    def visible_cm(self) -> float:
        return float(np.linalg.norm(np.diff(self.path, axis=0), axis=1).sum())


@dataclass
class LaneDetector:
    camera: CameraConfig
    lane_width_cm: float
    min_ink: float = MIN_INK
    _bev: BirdsEyeView | None = field(default=None, init=False)
    _size: tuple[int, int] = field(default=(0, 0), init=False)

    def view(self, frame: np.ndarray) -> BirdsEyeView:
        size = frame.shape[1], frame.shape[0]
        if self._bev is None or size != self._size:
            self._bev, self._size = BirdsEyeView(self.camera, size), size
        return self._bev

    def detect(self, frame: np.ndarray) -> LaneEstimate:
        return self.detect_flat(self.view(frame).warp(frame))

    def detect_flat(self, flat: np.ndarray, covered: np.ndarray | None = None) -> LaneEstimate:
        """Same, for a picture that is already flattened.

        covered: pixels hidden by obstacles, so their edges are not taken for lines.
        """
        bev = self._bev
        if bev is None:
            raise ValueError("call view() first")
        if covered is not None and covered.any():
            flat = _paint_over(flat, covered, bev.visible)
        ink, dark = _line_mask(flat, bev.visible, self.min_ink)
        candidates, walls = _split(ink)
        chain = _chain(candidates, walls)
        wall_path = None
        if len(chain) < CONFIDENT_DASHES:
            wall_path = _wall_path(walls, bev.visible, self.camera.forward_of_rear_axle_cm,
                                   self.lane_width_cm / 2)
        if not chain:
            return LaneEstimate(np.empty((0, 2)), candidates=tuple(candidates),
                                dark_lines=dark, wall_path=wall_path)
        path = np.vstack([[d.center - d.direction * d.length_cm / 2,
                           d.center + d.direction * d.length_cm / 2] for d in chain])
        return LaneEstimate(path, tuple(chain), tuple(candidates), dark,
                            min(1.0, len(chain) / 4), wall_path)


def _paint_over(flat: np.ndarray, covered: np.ndarray, visible: np.ndarray) -> np.ndarray:
    """Replace obstacles by the color of the sheet."""
    size = 2 * COVER_MARGIN_PX + 1
    covered = cv2.dilate(covered.astype(np.uint8), np.ones((size, size), np.uint8)).astype(bool)
    sample = flat[::4, ::4][(visible & ~covered)[::4, ::4]]
    flat = flat.copy()
    flat[covered] = np.median(sample, axis=0) if len(sample) else 0
    return flat


def _line_mask(flat: np.ndarray, visible: np.ndarray,
               min_ink: float) -> tuple[np.ndarray, bool]:
    """Thin marks, dark or light: whichever there is more of. So the sheet can have any color."""
    masks = [find_ink(flat, visible, min_ink, light_lines=light) for light in (False, True)]
    dark = bool(masks[0].sum() >= masks[1].sum())
    return masks[0 if dark else 1], dark


def _split(ink: np.ndarray) -> tuple[list[Dash], np.ndarray]:
    """Separate short dashes from long lines. Long lines are walls between lanes."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
    dashes, is_wall = [], np.zeros(count, bool)
    for i in range(1, count):
        x, y, w, h, area = stats[i]
        if area < 12:
            continue
        ys, xs = np.nonzero(labels[y:y + h, x:x + w] == i)
        points = BirdsEyeView.to_floor(np.column_stack([xs + x, ys + y]))
        center = points.mean(0)
        direction = np.linalg.eigh(np.cov(points.T))[1][:, 1]
        along = (points - center) @ direction
        across = (points - center) @ np.array([-direction[1], direction[0]])
        length, width = np.ptp(along) + 1 / PX_PER_CM, np.ptp(across) + 1 / PX_PER_CM
        if length > DASH_LENGTH_CM[1]:
            is_wall[i] = True
        elif length >= DASH_LENGTH_CM[0] and width <= MAX_DASH_WIDTH_CM \
                and length >= MIN_ELONGATION * width:
            dashes.append(Dash(center, direction, float(length)))
    return dashes, is_wall[labels]


def _chain(dashes: list[Dash], walls: np.ndarray) -> list[Dash]:
    """Follow dashes away from the car, never crossing a solid line.

    When the car stands across the road, the nearest dash does not tell which way the road goes
    on in the picture. So both ways are tried, and the longer chain wins.
    """
    seed = _pick(dashes, CAR_NOSE, np.array([1.0, 0.0]), walls, seed=True)
    if seed is None:
        return []
    chain = _follow(seed, dashes, walls)
    if abs(seed.direction[0]) < ACROSS:
        other = _follow(Dash(seed.center, -seed.direction, seed.length_cm), dashes, walls)
        chain = max(chain, other, key=len)
    return chain


def _follow(seed: Dash, dashes: list[Dash], walls: np.ndarray) -> list[Dash]:
    current: Dash | None = seed
    chain: list[Dash] = []
    while current is not None:
        chain.append(current)
        left = [d for d in dashes if all(d.center is not used.center for used in chain)]
        current = _pick(left, current.center, current.direction, walls, seed=False)
    return chain


def _pick(dashes: list[Dash], origin: np.ndarray, heading: np.ndarray, walls: np.ndarray,
          seed: bool) -> Dash | None:
    best, best_cost = None, math.inf
    for dash in dashes:
        step = dash.center - origin
        distance = float(np.linalg.norm(step))
        toward = step / max(distance, 1e-6)
        if seed:
            if abs(dash.center[1]) > MAX_SEED_SIDE_CM:
                continue
            direction = dash.direction * (1 if dash.direction @ toward >= 0 else -1)
            cost = distance
        else:
            direction = dash.direction * (1 if dash.direction @ toward >= 0 else -1)
            bend_out, bend_in = _angle(heading, toward), _angle(toward, direction)
            if not LINK_CM[0] <= distance <= LINK_CM[1] or max(bend_out, bend_in) > MAX_BEND:
                continue
            # A road goes on turning the same way. There and back is a jump to another line.
            if _turns(heading, toward) * _turns(toward, direction) < 0 and \
                    min(bend_out, bend_in) > MAX_JUMP:
                continue
            cost = distance * (1 + bend_out + bend_in)
        if cost < best_cost and not _crosses(walls, origin, dash.center):
            best, best_cost = Dash(dash.center, direction, dash.length_cm), cost
    return best


def _wall_path(walls: np.ndarray, visible: np.ndarray, camera_cm: float,
               half_lane_cm: float) -> np.ndarray:
    """Center line guessed from one solid line: half a lane in from it, on the car's side."""
    empty = np.empty((0, 2))
    direction = np.column_stack([np.cos(RAY_ANGLES), np.sin(RAY_ANGLES)])
    camera = np.array([camera_cm, 0.0])
    points = camera + RAY_LENGTHS_CM[None, :, None] * direction[:, None]
    pixels = np.round(BirdsEyeView.to_pixels(points.reshape(-1, 2))).astype(int)
    inside = ((pixels >= 0) & (pixels < [walls.shape[1], walls.shape[0]])).all(1)
    hit = np.zeros(len(pixels), bool)
    columns, rows = pixels[inside].T
    hit[inside] = (walls & visible)[rows, columns]
    hit = hit.reshape(len(RAY_ANGLES), -1)
    rays = np.nonzero(hit.any(1))[0]
    if len(rays) < 3:
        return empty
    reach = RAY_LENGTHS_CM[hit[rays].argmax(1)]
    line = camera + reach[:, None] * direction[rays]
    breaks = np.nonzero(np.linalg.norm(np.diff(line, axis=0), axis=1) > MAX_WALL_GAP_CM)[0] + 1
    pieces = [piece for piece in np.split(np.arange(len(line)), breaks) if len(piece) >= 3]
    if not pieces:
        return empty
    nearest = min(pieces, key=lambda piece: reach[piece].min())
    # Drive from the end that is closer to the car toward the far end.
    if reach[nearest[0]] > reach[nearest[-1]]:
        nearest = nearest[::-1]
    line = line[nearest]
    tangent = np.gradient(line, axis=0)
    tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-6)
    normal = np.column_stack([-tangent[:, 1], tangent[:, 0]])
    toward_car = np.sign(((camera - line) * normal).sum(1, keepdims=True))
    return line + normal * toward_car * half_lane_cm


def _turns(a: np.ndarray, b: np.ndarray) -> float:
    """Positive if b is to the right of a, negative if it is to the left."""
    return float(a[0] * b[1] - a[1] * b[0])


def _angle(a: np.ndarray, b: np.ndarray) -> float:
    return math.acos(max(-1.0, min(1.0, float(a @ b))))


def _crosses(walls: np.ndarray, start: np.ndarray, end: np.ndarray) -> bool:
    return _walls_between(walls, start, end) > 0


def _walls_between(walls: np.ndarray, start: np.ndarray, end: np.ndarray) -> int:
    """How many lines have to be crossed to get straight from one place to the other."""
    steps = max(2, round(float(np.linalg.norm(end - start)) * PX_PER_CM))
    points = start + np.linspace(0, 1, steps)[:, None] * (end - start)
    columns, rows = np.round(BirdsEyeView.to_pixels(points)).astype(int).T
    inside = (rows >= 0) & (rows < walls.shape[0]) & (columns >= 0) & (columns < walls.shape[1])
    on_wall = walls[rows[inside], columns[inside]] > 0
    return int(np.count_nonzero(np.diff(on_wall, prepend=False) & on_wall))
