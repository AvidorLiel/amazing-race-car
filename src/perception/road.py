"""Finds the road region the car is on: the floor between two solid black lines.

How it works, on the bird's-eye view:
1. ROI: only floor close enough for the camera to see a thin line clearly.
2. Ink is split into solid walls (the borders) and dashes. Long dashes are not borders, and
   short pieces next to a border belong to it.
3. Every floor point gets a cost: how far it is from "half a lane away from the nearest wall".
   That is zero on the middle of the road, also when only one of the two walls is visible.
   A dash lowers the cost a little, but too little to pull the path off the borders.
4. A path walks from the car along the lowest cost. It never steps over a wall, and it stops
   where there is no wall beside it and no dash under it. Then it is moved to midway between
   the left and the right wall, where both are seen.
5. The road is everything within half a lane of that path, cut off at the walls. The path
   limits the region, so it cannot leak through a gap in a wall into the next lane.
6. Between two borders there is always a dashed line. In a bend the real camera often sees only
   one border, and both sides of it look like a road. The side with the dashes is the right one:
   a path along the dashes wins over a path that has none.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import cv2
import numpy as np

from src.core.config import CameraConfig
from src.core.road import Road
from src.perception.bev import FAR_CM, HALF_WIDTH_CM, PX_PER_CM, BirdsEyeView
from src.perception.ink import MIN_INK, find_ink
from src.perception.lane import Dash, _chain, _split

ROW_SPACING_CM = 0.45          # farther away one camera row covers more floor than this
BORDER_PX = 6
MAX_WALL_GAP_CM = 3.4          # center dashes are always farther than this from a wall
IN_LINE = 0.75                  # cosine: a mark points at the wall within about 40 degrees
TOUCHING_CM = 1.0
INK_STRIDE = 7
MIN_WALL_CM = 2.0
MAX_LONG_DASH_CM = 13.0        # a longer mark is a border for sure
MAX_ROW_DASH_CM = 9.0          # in a row of marks with gaps between them, a dash can be this long
MIN_ROW = 3                    # so many marks in a row are a dashed line, not a broken border
WIDTH_TOLERANCE_CM = 1.8
MAX_INK_SHARE = 0.25           # more ink than this is noise, not lines

# The cost map is coarser than the view, and reaches back to the car for tight bends.
CELLS_PER_CM = 5
MAP_BACK_CM = -3.0
MAX_WALL_COST = 3.0
END_WINDOW_CELLS = 4
END_REACH_CELLS = 3
END_OFFSET = 0.68              # in theory 0.80 at the end of a line and 0.56 at a square corner
DASH_REACH_CM = 1.5
DASH_WEIGHT = 0.3              # below 1, so a crooked dash cannot pull the path off the borders
WALL_CLEARANCE_CM = 1.8        # a path closer to a wall than this is crossing it

CAR_MIDDLE = np.array([2.0, 0.0])
START_FORWARD_CM = 4.0
START_SIDES_CM = np.arange(-6.0, 6.1, 1.5)
START_TURNS = np.radians([-30, 0, 30])
STEP_CM = 1.0
MAX_STEPS = 45
STEP_TURNS = np.radians(np.arange(-32, 33, 8))
TURN_COST = 0.6
SIDE_COST = 0.12               # prefer the lane the car is in the middle of
MAX_ALONG_CM = 3.0             # a wall point farther ahead or behind is not beside the car
MAX_BLIND_STEPS = 5
MAX_START_STEPS = 10           # the road beside the car must come into view within this
BLIND_COST = 0.3
MIN_PATH_POINTS = 4

MIN_ROAD_DASHES = 2            # one mark can be a speck, two in a row are a center line
SURE_DASHES_CM = 8.0           # a row of dashes this long wins over a path that leaves it
BEFORE_DASHES_CM = 4           # the first dash also tells where the road was just before it
MAX_FROM_DASHES_CM = 2.0       # hand-drawn dashes are up to 1 cm off the middle, so is the path
WIDEST = 2.3                   # a border can be this many half-lanes from the dashes
MIN_BORDER_SHARE = 0.3         # of a path along dashes must have a border beside it
NO_DASH_SHARE = 0.5            # trust in a road without dashes, when there are dashes elsewhere

HALF_LANE_RANGE = (0.75, 1.1)  # believable half-lane, as a share of the configured one
HALF_LANE_BLEND = 0.3
EDGE_STEP_CM = 0.1
CONFIDENT_LENGTH_CM = 10.0
MAX_WIDTH_ERROR_CM = 1.5
MAX_SHIFT_CM = 0.6
ONE_WALL_SCORE, ONE_WALL_AND_DASH_SCORE, DASH_SCORE = 0.7, 0.85, 0.4
MAX_COLOR_STEP = 45
BESIDE_WALL_CM = 0.7
BESIDE_DASH_CM = 1.5
MAX_OFF_SHEET_SHARE = 0.3

WALL_END_CM = 2.5              # the piece of wall that tells where its hidden part goes
MIN_END_PX = 40
HIDDEN_WALL_CM = 9
MAX_WALL_BEND = 0.2            # radians per cm
HIDDEN_WALL_CELLS = 6


@dataclass(frozen=True)
class _LineMap:
    """What each floor cell knows about the lines around it."""

    wall_cm: np.ndarray         # distance to the nearest wall
    wall_point: np.ndarray      # (forward, right) of that wall
    at_end: np.ndarray          # that is where the wall stops: no proof of a road beside it
    dash_cm: np.ndarray         # distance to the nearest dash


class RoadSegmenter:
    def __init__(self, camera: CameraConfig, lane_width_cm: float,
                 min_ink: float = MIN_INK) -> None:
        self.camera = camera
        self._min_ink = min_ink
        self.half_lane_cm = lane_width_cm / 2       # corrected when both borders are seen
        self._half_range = np.array(HALF_LANE_RANGE) * lane_width_cm / 2
        self._pair_seen = False
        self.dashes: tuple[Dash, ...] = ()          # all that were seen in the last picture
        self._view: BirdsEyeView | None = None
        self._roi = self._near_border = np.empty((0, 0), bool)

    def segment(self, flat: np.ndarray, view: BirdsEyeView) -> Road:
        """The road in one flattened frame. Not found: an empty Road with confidence 0."""
        if view is not self._view:
            self._view, self._roi = view, region_of_interest(view)
            border = np.ones((2 * BORDER_PX + 1, 2 * BORDER_PX + 1), np.uint8)
            hidden = cv2.dilate((~view.visible).astype(np.uint8), border) > 0
            self._near_border = self._roi & hidden
        nothing = Road(np.zeros(view.visible.shape, bool))
        self.dashes = ()
        ink = find_ink(flat, view.visible, self._min_ink)
        if ink.sum() > MAX_INK_SHARE * view.visible.sum():
            return nothing
        dashes, walls = _split(ink)
        in_rows, dashes, walls = _find_dashed_rows(dashes, walls & self._roi)
        walls = _drop_long_dashes(walls, self.half_lane_cm)
        dashes, walls = _join_broken_walls(dashes, walls)
        walls &= self._roi
        dashes = [dash for dash in in_rows + dashes if _inside(self._roi, dash.center[None])[0]]
        self.dashes = tuple(dashes)
        lines = _measure_lines(walls, dashes)
        if not self._pair_seen:
            self._guess_half_lane(lines, dashes)
        cost = _cost_map(lines, self.half_lane_cm)
        _block_hidden_walls(cost, walls, self._near_border)
        center, dash_seen = _walk(lines, cost, self.half_lane_cm)
        roads = [self._road_along(flat, center, dash_seen, walls)]
        chain = _chain(dashes, walls)
        missed = len(chain) >= MIN_ROAD_DASHES and not dash_seen.any()
        along = _along_dashes(chain) if len(chain) >= MIN_ROAD_DASHES else np.empty((0, 2))
        if missed or (len(along) >= SURE_DASHES_CM / STEP_CM and _leaves(center, along)):
            if _bordered(along, walls, self.half_lane_cm) >= MIN_BORDER_SHARE:
                roads.insert(0, self._road_along(flat, along, np.ones(len(along), bool), walls,
                                                 on_dashes=True))
            if roads[-1].found and missed:
                roads[-1] = replace(roads[-1], confidence=NO_DASH_SHARE * roads[-1].confidence)
        return next((road for road in roads if road.found), nothing)

    def _road_along(self, flat: np.ndarray, center: np.ndarray, dash_seen: np.ndarray,
                    walls: np.ndarray, on_dashes: bool = False) -> Road:
        """The road around a path, between its borders. Empty if it does not look like one."""
        nothing = Road(np.zeros(walls.shape, bool))
        if len(center) < MIN_PATH_POINTS:
            return nothing
        reach_cm = (WIDEST if on_dashes else 1.5) * self.half_lane_cm
        left_cm, right_cm = _edge_distances(center, walls, reach_cm)
        pairs = (left_cm + right_cm)[np.isfinite(left_cm + right_cm)]
        if len(pairs) >= MIN_PATH_POINTS and self._learn_half_lane(pairs / 2):
            self._pair_seen = True
        center = _between_borders(center, left_cm, right_cm, self.half_lane_cm)
        left_cm, right_cm = _edge_distances(center, walls, reach_cm)
        confidence = _confidence(center, left_cm, right_cm, dash_seen, self.half_lane_cm,
                                 on_dashes)
        mask = _paint(center, walls, self._roi, self.half_lane_cm)
        if confidence <= 0 or not mask.any() or \
                not _is_on_sheet(flat, self._view.visible, center, left_cm, right_cm):
            return nothing
        normal = _right_of(center)
        on_left, on_right = np.isfinite(left_cm), np.isfinite(right_cm)
        left = center[on_left] - normal[on_left] * left_cm[on_left, None]
        right = center[on_right] + normal[on_right] * right_cm[on_right, None]
        return Road(mask, center, left, right, confidence)

    def _guess_half_lane(self, lines: _LineMap, dashes: list[Dash]) -> None:
        """Dashes are near the middle of a road, so their distance to a wall is half a lane."""
        if not dashes:
            return
        rows, columns, _ = _cells(np.array([dash.center for dash in dashes]), lines.wall_cm.shape)
        halves = lines.wall_cm[rows, columns]
        self._learn_half_lane(halves)

    def _learn_half_lane(self, halves: np.ndarray) -> bool:
        """Remember the width between frames: in a bend often only one border is in view."""
        halves = halves[(halves >= self._half_range[0]) & (halves <= self._half_range[1])]
        if len(halves) == 0:
            return False
        self.half_lane_cm += HALF_LANE_BLEND * (float(np.median(halves)) - self.half_lane_cm)
        return True


def region_of_interest(view: BirdsEyeView) -> np.ndarray:
    """The visible floor, up to where one camera row covers too much floor to trust."""
    forward = np.arange(view.nearest_cm(), FAR_CM - 1, 0.5)
    ahead = np.column_stack([forward, np.zeros(len(forward))])
    rows_per_cm = view.to_frame(ahead)[:, 1] - view.to_frame(ahead + [1.0, 0.0])[:, 1]
    far_cm = forward[rows_per_cm * ROW_SPACING_CM >= 1].max(initial=forward[0])
    roi = view.visible.copy()
    roi[:round((FAR_CM - far_cm) * PX_PER_CM)] = False
    return roi


def _find_dashed_rows(dashes: list[Dash],
                      walls: np.ndarray) -> tuple[list[Dash], list[Dash], np.ndarray]:
    """Split off the marks that surely belong to a dashed line: a row of short marks with gaps.

    Marks a little too long for a dash can be in it too. A border with a hole in it is not such
    a row: its pieces are long. This works however wide the road is.
    Returns the marks in rows, the other dashes, and the walls without the marks in rows.
    """
    count, labels, stats, _ = cv2.connectedComponentsWithStats(walls.astype(np.uint8))
    sizes = np.hypot(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]) / PX_PER_CM
    marks = [(dash, 0) for dash in dashes if dash.length_cm >= MIN_WALL_CM / 2]
    others = [dash for dash in dashes if dash.length_cm < MIN_WALL_CM / 2]
    for i in range(1, count):
        if MIN_WALL_CM <= sizes[i] <= MAX_ROW_DASH_CM:
            x, y, w, h = stats[i, :4]
            rows, columns = np.nonzero(labels[y:y + h, x:x + w] == i)
            ink = BirdsEyeView.to_floor(np.column_stack([columns + x, rows + y]))
            direction = np.linalg.eigh(np.cov(ink.T))[1][:, 1]
            marks.append((Dash(ink.mean(0), direction, float(np.ptp(ink @ direction))), i))
    ends = [mark.center + np.outer([-0.5, 0.5], mark.direction) * mark.length_cm
            for mark, _ in marks]
    rows, columns = np.nonzero(walls & (sizes > MAX_ROW_DASH_CM)[labels])
    border = BirdsEyeView.to_floor(np.column_stack([columns, rows])[::INK_STRIDE])
    in_border = [len(border) > 0 and _goes_on(end, border) for end in ends]
    links = [[k for k in range(len(marks)) if k != j and not in_border[k]
              and _goes_on(ends[j], ends[k]) and _goes_on(ends[k], ends[j])]
             for j in range(len(marks))]
    in_rows, walls = [], walls.copy()
    for j, (mark, i) in enumerate(marks):
        row, waiting = {j}, [] if in_border[j] else [j]
        while waiting:
            new = set(links[waiting.pop()]) - row
            row |= new
            waiting.extend(new)
        if len(row) >= MIN_ROW:
            in_rows.append(mark)
            if i:
                walls[labels == i] = False
        elif i == 0:
            others.append(mark)
    return in_rows, others, walls


def _drop_long_dashes(walls: np.ndarray, half_cm: float) -> np.ndarray:
    """Remove marks as long as a wall that are really a long dash, or dashes that touch.

    The rule of the track: a dash has a border half a lane away. A border has its partner a full
    lane away, or nothing. The shortest marks are judged first, because dashes are the short ones.
    """
    count, labels, stats, _ = cv2.connectedComponentsWithStats(walls.astype(np.uint8))
    sizes = np.hypot(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]) / PX_PER_CM
    walls = walls & (sizes >= MIN_WALL_CM)[labels]   # specks cut off by the edge of the ROI
    offsets = np.arange(1.0, 2 * half_cm + WIDTH_TOLERANCE_CM, 0.2)
    for i in np.argsort(sizes[1:]) + 1:
        if sizes[i] < MIN_WALL_CM:
            continue
        if sizes[i] > MAX_LONG_DASH_CM:
            break
        x, y, w, h = stats[i, :4]
        rows, columns = np.nonzero(labels[y:y + h, x:x + w] == i)
        ink = BirdsEyeView.to_floor(np.column_stack([columns + x, rows + y]))
        middle = ink.mean(0)
        direction = np.linalg.eigh(np.cov(ink.T))[1][:, 1]
        along = (ink - middle) @ direction
        spots = np.array([ink[np.abs(along - np.quantile(along, share)).argmin()]
                          for share in (0.15, 0.3, 0.5, 0.7, 0.85)])
        normal = np.array([-direction[1], direction[0]])
        gaps = []
        for side in (-1, 1):
            points = spots[:, None] + side * offsets[None, :, None] * normal
            hit = _inside(walls & (labels != i), points.reshape(-1, 2)).reshape(len(spots), -1)
            gaps.append(np.median(np.where(hit.any(1), offsets[hit.argmax(1)], np.inf)))
        near_half = [abs(gap - half_cm) < WIDTH_TOLERANCE_CM for gap in gaps]
        near_full = [abs(gap - 2 * half_cm) < WIDTH_TOLERANCE_CM for gap in gaps]
        if any(near_half) and not any(near_full):
            walls[labels == i] = False
    return walls


def _join_broken_walls(dashes: list[Dash], walls: np.ndarray) -> tuple[list[Dash], np.ndarray]:
    """A short mark in line with a wall that nearly touches it is a piece of that wall.

    A center dash can be as near to a wall in a badly drawn bend, but beside it, not in line.
    """
    joined = walls.astype(np.uint8)
    rows, columns = np.nonzero(walls)
    ink = BirdsEyeView.to_floor(np.column_stack([columns, rows])[::INK_STRIDE])
    waiting = [(dash, dash.center + np.outer([-0.5, 0.5], dash.direction) * dash.length_cm)
               for dash in dashes if dash.length_cm >= MIN_WALL_CM / 2]
    found = len(ink) > 0
    while found:                                     # a piece can be next to another piece
        near = [_goes_on(ends, ink) for _, ends in waiting]
        found = any(near)
        pieces = [ends for (_, ends), is_near in zip(waiting, near) if is_near]
        waiting = [mark for mark, is_near in zip(waiting, near) if not is_near]
        for ends in pieces:
            start, end = np.round(BirdsEyeView.to_pixels(ends)).astype(int).tolist()
            cv2.line(joined, start, end, 1, 3)
            ink = np.vstack([ink, ends])
    return [dash for dash, _ in waiting], joined > 0


def _goes_on(ends: np.ndarray, ink: np.ndarray) -> bool:
    """Does the mark between these two ends point at wall ink just past one of them?"""
    away = ink - ends[:, None]
    distance = np.linalg.norm(away, axis=2)
    side, nearest = np.unravel_index(distance.argmin(), distance.shape)
    gap = distance[side, nearest]
    if gap >= MAX_WALL_GAP_CM:
        return False
    outward = ends[side] - ends[1 - side]
    along = away[side, nearest] @ outward / max(np.linalg.norm(outward), 1e-6)
    return bool(gap < TOUCHING_CM or along > IN_LINE * gap)


def _pixels(floor: np.ndarray) -> np.ndarray:
    return np.round(BirdsEyeView.to_pixels(floor)).astype(int).T


def _inside(area: np.ndarray, floor: np.ndarray) -> np.ndarray:
    """For each floor point: is it in the picture, and is the yes/no area set there?"""
    columns, rows = _pixels(floor)
    ok = (rows >= 0) & (rows < area.shape[0]) & (columns >= 0) & (columns < area.shape[1])
    ok[ok] = area[rows[ok], columns[ok]]
    return ok


def _measure_lines(walls: np.ndarray, dashes: list[Dash]) -> _LineMap:
    shrink = PX_PER_CM // CELLS_PER_CM
    rows, columns = walls.shape[0] // shrink, walls.shape[1] // shrink
    all_rows = round((FAR_CM - MAP_BACK_CM) * CELLS_PER_CM)
    clear = np.ones((all_rows, columns), np.uint8)
    small = cv2.resize(walls.astype(np.uint8) * 255, (columns, rows), interpolation=cv2.INTER_AREA)
    clear[:rows][small > 100] = 0
    if clear.all():
        wall_cm = np.full(clear.shape, 99.0, np.float32)
        wall_point = np.full((*clear.shape, 2), 99.0)
        at_end = np.ones(clear.shape, bool)
    else:
        wall_cm, labels = cv2.distanceTransformWithLabels(
            clear, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        wall_cm = wall_cm / CELLS_PER_CM
        wall_rows, wall_columns = np.nonzero(clear == 0)
        places = np.zeros((labels.max() + 1, 2))
        places[labels[wall_rows, wall_columns]] = np.column_stack(
            [FAR_CM - wall_rows / CELLS_PER_CM, wall_columns / CELLS_PER_CM - HALF_WIDTH_CM])
        wall_point = places[labels]
        at_end = _wall_ends(clear == 0)[wall_rows, wall_columns]
        is_end = np.zeros(len(places), bool)
        is_end[labels[wall_rows, wall_columns]] = at_end
        at_end = is_end[labels]
    no_dash = np.ones(clear.shape, np.uint8)
    for dash in dashes:
        ends = dash.center + np.outer([-0.5, 0.5], dash.direction) * dash.length_cm
        start, end = np.round(BirdsEyeView.to_pixels(ends) / shrink).astype(int).tolist()
        cv2.line(no_dash, start, end, 0)
    dash_cm = np.full(clear.shape, 99.0, np.float32) if no_dash.all() else \
        cv2.distanceTransform(no_dash, cv2.DIST_L2, 5) / CELLS_PER_CM
    return _LineMap(wall_cm, wall_point, at_end, dash_cm)


def _wall_ends(wall: np.ndarray) -> np.ndarray:
    """Wall cells where the wall stops: the wall nearby is all on one side of them."""
    rows, columns = np.indices(wall.shape, np.float32)
    weight = wall.astype(np.float32)
    blurred = [cv2.GaussianBlur(layer, (0, 0), END_WINDOW_CELLS)
               for layer in (weight, weight * rows, weight * columns)]
    total = np.maximum(blurred[0], 1e-6)
    offset = np.hypot(blurred[1] / total - rows, blurred[2] / total - columns)
    ends = wall & (offset > END_OFFSET * END_WINDOW_CELLS)
    size = 2 * END_REACH_CELLS + 1
    return cv2.dilate(ends.astype(np.uint8), np.ones((size, size), np.uint8)) > 0


def _cost_map(lines: _LineMap, half_cm: float) -> np.ndarray:
    """Zero in the middle of the road, higher away from it, infinite at a wall."""
    cost = np.minimum(np.abs(lines.wall_cm - half_cm), MAX_WALL_COST)
    cost += DASH_WEIGHT * np.minimum(lines.dash_cm, DASH_REACH_CM)
    cost[lines.wall_cm < WALL_CLEARANCE_CM] = np.inf
    return cost


def _block_hidden_walls(cost: np.ndarray, walls: np.ndarray, near_border: np.ndarray) -> None:
    """Guess how walls go on where they leave the picture, so that no path sneaks past them."""
    count, _, _, exits = cv2.connectedComponentsWithStats((walls & near_border).astype(np.uint8))
    if count == 1:
        return
    rows, columns = np.nonzero(walls)
    ink = BirdsEyeView.to_floor(np.column_stack([columns, rows]))
    hidden = np.zeros(cost.shape, np.uint8)
    for end in BirdsEyeView.to_floor(exits[1:]):
        away = np.abs(ink - end).max(1)
        last = ink[away < WALL_END_CM]
        before = ink[(away >= WALL_END_CM) & (away < 2 * WALL_END_CM)]
        if len(last) < MIN_END_PX:
            continue
        last = last.mean(0)
        if np.linalg.norm(end - last) < 0.3 * WALL_END_CM:
            continue                                 # the wall goes on to both sides: not an end
        points = BirdsEyeView.to_pixels(_continue_wall(end, last, before))
        cells = np.round(points * CELLS_PER_CM / PX_PER_CM).astype(np.int32)
        cv2.polylines(hidden, [cells], False, 1, HIDDEN_WALL_CELLS)
    cost[hidden > 0] = np.inf


def _continue_wall(end: np.ndarray, last: np.ndarray, before: np.ndarray) -> np.ndarray:
    """Points past the end of a wall, bending on the way it already bends.

    last: middle of the piece next to the end. before: wall points of the piece before that.
    """
    x, y = end - last
    angle, bend = np.arctan2(y, x), 0.0
    if len(before) >= MIN_END_PX:
        x, y = last - before.mean(0)
        turn = (angle - np.arctan2(y, x) + np.pi) % (2 * np.pi) - np.pi
        bend = np.clip(turn / WALL_END_CM, -MAX_WALL_BEND, MAX_WALL_BEND)
    angles = angle + bend * np.arange(HIDDEN_WALL_CM)
    steps = np.column_stack([np.cos(angles), np.sin(angles)])
    return end + np.vstack([[0, 0], np.cumsum(steps, axis=0)])


def _cells(points: np.ndarray, shape: tuple[int, int]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Map rows and columns of floor points, and which points are on the map."""
    rows = np.round((FAR_CM - points[..., 0]) * CELLS_PER_CM).astype(int)
    columns = np.round((points[..., 1] + HALF_WIDTH_CM) * CELLS_PER_CM).astype(int)
    on_map = (rows >= 0) & (rows < shape[0]) & (columns >= 0) & (columns < shape[1])
    rows = np.minimum(np.maximum(rows, 0), shape[0] - 1)            # faster than clip()
    return rows, np.minimum(np.maximum(columns, 0), shape[1] - 1), on_map


def _walk(lines: _LineMap, cost: np.ndarray,
          half_cm: float) -> tuple[np.ndarray, np.ndarray]:
    """Walk ahead from several places around the car at once, and keep the best walk.

    Returns the path and, for each of its points, whether a dash is there.
    """
    sides, turns = (a.ravel() for a in np.meshgrid(START_SIDES_CM, START_TURNS))
    place = np.column_stack([np.full(len(sides), START_FORWARD_CM), sides])
    alive = _reachable(cost, place)
    if not alive.any():
        return np.empty((0, 2)), np.empty(0, bool)
    place, sides, turns, alive = place[alive], sides[alive], turns[alive], alive[alive]
    walkers = np.arange(len(sides))
    blind = np.zeros(len(sides), int)
    started = np.zeros(len(sides), bool)
    score = -SIDE_COST * np.abs(sides)
    places, seen, dash_seen = [], [], []
    for _ in range(MAX_STEPS):
        angles = turns[:, None] + STEP_TURNS
        options = place[:, None] + STEP_CM * np.stack([np.cos(angles), np.sin(angles)], axis=2)
        rows, columns, on_map = _cells(options, cost.shape)
        price = np.where(on_map, cost[rows, columns], np.inf) + TURN_COST * np.abs(STEP_TURNS)
        best = price.argmin(1)
        alive &= np.isfinite(price[walkers, best])
        place, turns = options[walkers, best], angles[walkers, best]
        rows, columns = rows[walkers, best], columns[walkers, best]
        ahead = np.column_stack([np.cos(turns), np.sin(turns)])
        wall = lines.wall_point[rows, columns]
        along = np.abs(((wall - place) * ahead).sum(1))
        error = np.abs(lines.wall_cm[rows, columns] - half_cm)
        on_dash = alive & (lines.dash_cm[rows, columns] < 0.5)
        beside = (along < MAX_ALONG_CM) & ~lines.at_end[rows, columns] & (error < MAX_WALL_COST)
        # The first wall beside the path must have the path and the car on the same side.
        same_side = ((CAR_MIDDLE - wall) * (place - wall)).sum(1) > 0
        alive &= started | ~beside | same_side
        started |= alive & beside               # only a border shows that a road starts here
        supported = alive & started & (beside | on_dash)
        blind = np.where(supported, 0, blind + started)
        alive &= (blind <= MAX_BLIND_STEPS) & (started | (len(places) < MAX_START_STEPS))
        score += np.where(supported, 1 - np.minimum(price[walkers, best], 9) / 4,
                          -BLIND_COST * ~started)
        places.append(place)
        seen.append(supported)
        dash_seen.append(on_dash)
        if not alive.any():
            break
    winner = int(score.argmax())
    used = np.nonzero(np.array(seen)[:, winner])[0]
    if len(used) == 0:
        return np.empty((0, 2)), np.empty(0, bool)
    keep = slice(used[0], used[-1] + 1)
    return _smooth(np.array(places)[keep, winner]), np.array(dash_seen)[keep, winner]


def _along_dashes(chain: list[Dash]) -> np.ndarray:
    """A path with a point every cm, from the first dash of the chain to the last."""
    ends = np.vstack([dash.center + np.outer([-0.5, 0.5], dash.direction) * dash.length_cm
                      for dash in chain])
    length = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(ends, axis=0), axis=1))])
    places = np.arange(0, length[-1], STEP_CM)
    return _smooth(np.column_stack([np.interp(places, length, ends[:, i]) for i in (0, 1)]))


def _leaves(path: np.ndarray, dashes: np.ndarray) -> bool:
    """Does the path go beside the dashes instead of over them?"""
    if len(path) < 2:
        return True
    back = dashes[0] - dashes[min(3, len(dashes) - 1)]
    back = np.arange(BEFORE_DASHES_CM, 0, -1)[:, None] * back / max(np.linalg.norm(back), 1e-6)
    dashes = np.vstack([dashes[0] + back, dashes])
    gaps = np.linalg.norm(dashes[:, None] - path[None], axis=2)
    for gap in (gaps, gaps.T):                       # not where one of the two has ended
        nearest = gap.argmin(1)
        beside = (nearest > 0) & (nearest < gap.shape[1] - 1)
        if (gap.min(1)[beside] > MAX_FROM_DASHES_CM).any():
            return True
    return False


def _bordered(path: np.ndarray, walls: np.ndarray, half_cm: float) -> float:
    """The share of a path along dashes that has a border on either side, not too near."""
    if len(path) < MIN_PATH_POINTS:
        return 0.0
    gaps = np.stack(_edge_distances(path, walls, WIDEST * half_cm))
    return float((np.isfinite(gaps) & (gaps > half_cm - WIDTH_TOLERANCE_CM)).any(0).mean())


def _reachable(cost: np.ndarray, places: np.ndarray) -> np.ndarray:
    """Which places have no wall between them and the car."""
    share = np.linspace(0, 1, 15)[:, None, None]
    rows, columns, _ = _cells(CAR_MIDDLE + share * (places - CAR_MIDDLE), cost.shape)
    return np.isfinite(cost[rows, columns]).all(0)


def _smooth(path: np.ndarray) -> np.ndarray:
    result = path.copy()
    result[1:-1] = (path[:-2] + 2 * path[1:-1] + path[2:]) / 4
    return result


def _right_of(path: np.ndarray) -> np.ndarray:
    """For each path point, the unit direction to the right of the path."""
    ahead = np.gradient(path, axis=0)
    ahead /= np.maximum(np.linalg.norm(ahead, axis=1, keepdims=True), 1e-6)
    return np.column_stack([-ahead[:, 1], ahead[:, 0]])


def _edge_distances(center: np.ndarray, walls: np.ndarray,
                    reach_cm: float) -> tuple[np.ndarray, np.ndarray]:
    """From each center point straight to the left and right: cm to the wall, inf if none."""
    offsets = np.arange(EDGE_STEP_CM, reach_cm, EDGE_STEP_CM)
    normal = _right_of(center)
    result = []
    for sign in (-1, 1):
        points = center[:, None] + sign * offsets[None, :, None] * normal[:, None]
        hit = _inside(walls, points.reshape(-1, 2)).reshape(len(center), -1)
        result.append(np.where(hit.any(1), offsets[hit.argmax(1)], np.inf))
    return result[0], result[1]


def _between_borders(center: np.ndarray, left_cm: np.ndarray, right_cm: np.ndarray,
                     half_cm: float) -> np.ndarray:
    """Move the path to midway between the two borders, where both are seen a lane apart."""
    pair = np.abs(left_cm + right_cm - 2 * half_cm) < MAX_WIDTH_ERROR_CM
    shift = np.zeros(len(center))
    shift[pair] = ((right_cm[pair] - left_cm[pair]) / 2).clip(-MAX_SHIFT_CM, MAX_SHIFT_CM)
    return _smooth(center + shift[:, None] * _right_of(center))


def _confidence(center: np.ndarray, left_cm: np.ndarray, right_cm: np.ndarray,
                dash_seen: np.ndarray, half_cm: float, on_dashes: bool) -> float:
    """High for a long piece of road of the right width with both borders in view.

    on_dashes: the path was found along the dashes. They show the middle also where the road is
    wider than usual, so one border that is not too near is enough.
    """
    sides = np.stack([left_cm, right_cm])
    seen = np.isfinite(sides)
    error = np.where(seen, sides, half_cm) - half_cm
    if on_dashes:
        error = np.where(seen, np.maximum(-error, 0), MAX_WIDTH_ERROR_CM).min(0)
        error[~seen.any(0)] = 0                      # no_wall already lowers the score there
    else:
        error = np.abs(error).max(0)
    one_wall = np.where(dash_seen, ONE_WALL_AND_DASH_SCORE, ONE_WALL_SCORE)
    no_wall = np.where(dash_seen, DASH_SCORE, 0.0)
    proof = np.where(seen.all(0), 1.0, np.where(seen.any(0), one_wall, no_wall))
    fit = (1 - error / MAX_WIDTH_ERROR_CM).clip(0, 1)
    length = np.linalg.norm(np.diff(center, axis=0), axis=1).sum()
    return float(min(1.0, length / CONFIDENT_LENGTH_CM) * (proof * fit).mean())


def _paint(center: np.ndarray, walls: np.ndarray, roi: np.ndarray, half_cm: float) -> np.ndarray:
    """The road region: a brush of one lane width along the path, cut off at the walls."""
    brush = np.zeros(walls.shape, np.uint8)
    line = np.round(BirdsEyeView.to_pixels(center)).astype(np.int32)
    cv2.polylines(brush, [line], False, 1, round(2 * half_cm * PX_PER_CM))
    region = (brush > 0) & roi & ~walls
    # Keep the largest piece: slivers behind a wall are not our road.
    x, y, w, h = cv2.boundingRect(brush)
    part = region[y:y + h, x:x + w]
    count, labels, stats, _ = cv2.connectedComponentsWithStats(part.astype(np.uint8),
                                                               connectivity=4)
    if count > 1:
        region[y:y + h, x:x + w] = labels == 1 + stats[1:, cv2.CC_STAT_AREA].argmax()
    return region


def _is_on_sheet(flat: np.ndarray, visible: np.ndarray, center: np.ndarray, left_cm: np.ndarray,
                 right_cm: np.ndarray) -> bool:
    """Is the floor beside the walls the same color as the floor next to the dashes?

    If not, the edge of the sheet lies between them, and this is not the road.
    """
    normal = _right_of(center)
    steps = 0
    for sign, wall_cm in ((-1, left_cm), (1, right_cm)):
        by_wall = np.isfinite(wall_cm) & (wall_cm > BESIDE_DASH_CM + BESIDE_WALL_CM)
        middle = center[by_wall] + sign * BESIDE_DASH_CM * normal[by_wall]
        offset = sign * (wall_cm[by_wall, None] - BESIDE_WALL_CM)
        beside = center[by_wall] + offset * normal[by_wall]
        both = _inside(visible, middle) & _inside(visible, beside)
        if not both.any():
            continue
        colors = [flat[rows, columns].astype(int) for columns, rows
                  in (_pixels(middle[both]), _pixels(beside[both]))]
        steps = max(steps, np.mean(np.abs(colors[0] - colors[1]).max(1) > MAX_COLOR_STEP))
    return steps < MAX_OFF_SHEET_SHARE
