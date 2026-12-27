"""Finds the road region the car is on: the floor between two solid black lines.

How it works, on the bird's-eye view:
1. ROI: only floor close enough for the camera to see a thin line clearly.
2. Ink is split into walls (the borders) and dashes by where the marks end: a border goes on
   until the edge of the view, a dash ends in the middle of it. So the length of the dashes does
   not matter. Short pieces next to a border belong to it.
3. Every floor point gets a cost: how far it is from "half a lane away from the nearest wall".
   That is zero on the middle of the road, also when only one of the two walls is visible.
   A dash lowers the cost a little, but too little to pull the path off the borders.
4. The dashes lead. Between two borders there is always a dashed line, so if a row of dashes with
   a border beside it starts at the car, the path goes along it. This also holds where the road
   is wider or narrower than usual, and tells on which side of a single border the road is.
   From the end of the row, or from the car if there is no row, the path walks on along the
   lowest cost. It never steps over a wall, and it stops where there is no wall beside it and no
   dash under it. Then it is moved to midway between the two walls, where both are seen.
5. A border looks the same from both sides. So a road without dashes is not believed when there is a
   row of dashes behind its border: then the car is outside, and the road is where the dashes are.
6. The road is everything between that path and the walls beside it, and half a lane where no
   wall is seen. The path limits the region, so it cannot leak through a gap in a wall into the
   next lane.
7. It comes with a trust from 0 to 1. Below min_confidence (configs/driver.yaml) the driver does
   not steer by it.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import cv2
import numpy as np

from src.core.config import CameraConfig
from src.core.road import Road
from src.perception.bev import FAR_CM, HALF_WIDTH_CM, PX_PER_CM, BirdsEyeView
from src.perception.ink import MIN_INK, board_color, find_ink
from src.perception.lane import (CAR_NOSE, MAX_DASH_WIDTH_CM, MIN_ELONGATION, Dash, _chain, _follow,
                                 _walls_between)

ROW_SPACING_CM = 0.45          # farther away one camera row covers more floor than this
BORDER_PX = 6
MAX_WALL_GAP_CM = 3.4          # center dashes are always farther than this from a wall
IN_LINE = 0.75                  # cosine: a mark points at the wall within about 40 degrees
TOUCHING_CM = 1.0
INK_STRIDE = 7
MIN_WALL_CM = 2.0
MIN_MARK_PX = 12
SHORTEST_DASH_CM = 0.9
# The longest mark that is a dash for sure, by how many of its ends are inside the picture.
LONGEST_DASH_CM = (0.0, 7.0, 13.0)
MAX_DASH_GAP_CM = 5.0          # between the end of a dash and the start of the next one
LONGEST_UNSURE_CM = 20.0       # a longer mark is a border for sure
LONGEST_ALONE_CM = 5.5         # the longest dash in a picture without any border
NEAR_BORDER = 1.6              # half lanes: a mark this near to a border is not the other border
EDGE_CM = 0.6                  # an end nearer than this to the edge of the view was cut off there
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
MAX_START_STEPS = 13           # the road beside the car must come into view within this
BLIND_COST = 0.3
MIN_PATH_POINTS = 4

MIN_ROW_CM = 3                 # a shorter row of dashes can be a speck
MIN_ROAD_DASHES = 2            # one mark can be a speck, two in a row are a center line
SAME_ROAD_CM = 3.0             # rows of dashes that are this equally near to the road we know can both be on it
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
COLOR_SAMPLES = 8              # about one per cm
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
    walls: np.ndarray           # (forward, right) of all wall cells
    wall_id: np.ndarray         # which of them is the nearest one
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
        self.ink = np.zeros((0, 0), np.uint8)       # 1 where a line was seen in it
        self._view: BirdsEyeView | None = None
        self._roi = self._near_border = np.empty((0, 0), bool)

    @property
    def floor(self) -> np.ndarray:
        """The part of the flat picture in which lines are looked for."""
        return self._roi

    def segment(self, flat: np.ndarray, view: BirdsEyeView, known: np.ndarray | None = None,
                inside: bool = False) -> Road:
        """The road in one flattened frame. Not found: an empty Road with confidence 0.

        known: the road as the driver remembers it, seen from the car. It is used only when the car is
        not on a road, to tell which of two roads is ours, and which way it goes.
        inside: the driver is sure that the car is on its road. Then a road behind a border is another lane.
        """
        if view is not self._view:
            self._view, self._roi = view, region_of_interest(view)
            border = np.ones((2 * BORDER_PX + 1, 2 * BORDER_PX + 1), np.uint8)
            hidden = cv2.dilate((~view.visible).astype(np.uint8), border) > 0
            self._near_border = self._roi & hidden
        nothing = Road(np.zeros(view.visible.shape, bool))
        self.dashes, self.ink = (), np.zeros(view.visible.shape, np.uint8)
        ink = find_ink(flat, view.visible, self._min_ink)
        if ink.sum() > MAX_INK_SHARE * view.visible.sum():
            return nothing
        self.ink = ink
        dashes, walls = _join_broken_walls(*_sort_marks(ink, self._roi, self.half_lane_cm))
        walls &= self._roi
        self.dashes = tuple(dashes)
        chain = _chain(dashes, walls)
        lines = _measure_lines(walls, dashes)
        if not self._pair_seen:
            self._guess_half_lane(lines, dashes)
        center, on_dash = self._path_from(chain, lines, walls)
        if not on_dash.any() and not inside:
            behind = _our_way(_rows_behind_border(dashes, lines, walls, self.half_lane_cm), known)
            beside, on_its_dash = self._path_from(behind, lines, walls)
            if len(behind) and on_its_dash.any():
                return replace(self._road_along(flat, beside, on_its_dash, walls), beside=True)
        road = self._road_along(flat, center, on_dash, walls)
        if len(chain) >= MIN_ROAD_DASHES and not on_dash.any():
            road = replace(road, confidence=NO_DASH_SHARE * road.confidence)
        return road

    def _path_from(self, chain: list[Dash], lines: _LineMap,
                   walls: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The middle of the road and where dashes are on it: along these dashes if there is a border
        beside them, and on from there. Else from the car, along the borders."""
        row = _along_dashes(chain)
        borders = _borders_beside(row, lines.walls, self.half_lane_cm)
        leads = len(row) >= MIN_ROW_CM and borders.share() >= MIN_BORDER_SHARE
        half_cm = np.full(len(lines.walls), self.half_lane_cm)
        if leads:
            half_cm = borders.middle_cm(self.half_lane_cm)
        half_cm = half_cm[lines.wall_id]
        cost = _cost_map(lines, half_cm)
        _block_hidden_walls(cost, walls, self._near_border)
        if not leads:
            return _walk(lines, cost, half_cm)
        ahead, on_dash = _walk(lines, cost, half_cm, row)
        return np.vstack([row, ahead]), np.concatenate([np.ones(len(row), bool), on_dash])

    def _road_along(self, flat: np.ndarray, center: np.ndarray, dash_seen: np.ndarray,
                    walls: np.ndarray) -> Road:
        """The road around a path, between its borders. Empty if it does not look like one."""
        nothing = Road(np.zeros(walls.shape, bool))
        on_dashes = bool(dash_seen.any())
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
        normal = _right_of(center)
        on_left, on_right = np.isfinite(left_cm), np.isfinite(right_cm)
        left = center[on_left] - normal[on_left] * left_cm[on_left, None]
        right = center[on_right] + normal[on_right] * right_cm[on_right, None]
        sides = [np.vstack([center[on_left], left[::-1]]), np.vstack([center[on_right], right[::-1]])]
        mask = _paint(center, sides, walls, self._roi, self.half_lane_cm)
        if confidence <= 0 or not mask.any() or \
                not self._is_on_sheet(flat, center, left_cm, right_cm, on_dashes):
            return nothing
        return Road(mask, center, left, right, confidence)

    def _is_on_sheet(self, flat: np.ndarray, center: np.ndarray, left_cm: np.ndarray,
                     right_cm: np.ndarray, on_dashes: bool) -> bool:
        """Does the floor keep its color all the way from the middle of the road to the walls?

        A sudden change is the edge of the sheet, so this is not the road. A slow one is only shade, and
        a bright stripe is only light that shines back from the board. Beside a window or a glass door such
        a stripe hid the road in our own drives, always at the same place, and the car stopped or drove off.
        So a road with dashes may have places that are brighter than the board. Without dashes it can as
        well be a white table beside the board, and then nothing may change.
        """
        board = board_color(flat, self._view.visible, self.ink)
        looks = [np.minimum(flat, board)] if on_dashes else [np.minimum(flat, board), flat]
        return not any(_color_changes(look, self._view.visible, center, left_cm, right_cm) for look in looks)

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


def _sort_marks(ink: np.ndarray, roi: np.ndarray,
                half_lane_cm: float) -> tuple[list[Dash], np.ndarray]:
    """Tell dashes from borders: a border goes around the board, so in the picture it ends only
    where the view ends. A dash ends in the middle of the picture.

    So it does not matter how long the dashes were drawn, or how wide the road is.

    Not so easy: a mark that is cut off at the edge of the view, and two far dashes that look like
    one long mark. It is a dash if a row of dashes leads to it and there is no other row beside it,
    or if it is between two borders. A short one needs only one border: it is too near to it to be
    the border on the other side.
    """
    count, labels, stats, _ = cv2.connectedComponentsWithStats((ink > 0).astype(np.uint8)
                                                               & roi.astype(np.uint8))
    to_edge = cv2.distanceTransform(np.pad(roi, 1).astype(np.uint8), cv2.DIST_L2, 5)[1:-1, 1:-1]
    dashes, number, unsure, is_wall = [], [], [], np.zeros(count, bool)
    for i in range(1, count):
        x, y, w, h, area = stats[i]
        if area < MIN_MARK_PX:
            continue
        if np.hypot(w, h) > LONGEST_UNSURE_CM * PX_PER_CM:
            is_wall[i] = True
            continue
        rows, columns = np.nonzero(labels[y:y + h, x:x + w] == i)
        points = BirdsEyeView.to_floor(np.column_stack([columns + x, rows + y]))
        center = points.mean(0)
        direction = np.linalg.eigh(np.cov(points.T))[1][:, 1]
        along = (points - center) @ direction
        length = float(np.ptp(along)) + 1 / PX_PER_CM
        width = np.ptp((points - center) @ np.array([-direction[1], direction[0]])) + 1 / PX_PER_CM
        ends = [along.argmin(), along.argmax()]
        free = sum(to_edge[rows[end] + y, columns[end] + x] > EDGE_CM * PX_PER_CM for end in ends)
        if length > LONGEST_DASH_CM[free]:
            unsure.append((i, Dash(center, direction, length)))
        elif length >= SHORTEST_DASH_CM and width <= MAX_DASH_WIDTH_CM \
                and length >= MIN_ELONGATION * width:
            dashes.append(Dash(center, direction, length))
            number.append(i)
    rows, columns = np.nonzero(is_wall[labels])
    borders = BirdsEyeView.to_floor(np.column_stack([columns, rows])[::INK_STRIDE])
    unsure.sort(key=lambda numbered: -numbered[1].length_cm)
    while unsure:
        row = np.vstack([_ends(dash) for dash in dashes] or [np.empty((0, 2))])
        i, mark = next(((i, mark) for i, mark in unsure
                        if _goes_on(_ends(mark), row, MAX_DASH_GAP_CM)), unsure[0])
        unsure = [numbered for numbered in unsure if numbered[0] != i]
        long = mark.length_cm > LONGEST_DASH_CM[1]
        in_row = _goes_on(_ends(mark), row, MAX_DASH_GAP_CM)
        if in_row and not (long and _sides_beside(mark, row, half_lane_cm)) \
                or _sides_beside(mark, borders, half_lane_cm) >= (2 if long else 1):
            dashes.append(mark)
            number.append(i)
        elif mark.length_cm >= MIN_WALL_CM:
            is_wall[i] = True
            borders = np.vstack([borders, _ends(mark), mark.center])
    if not is_wall.any():
        # The camera never sees dashes alone, so the long marks are pieces of a broken border.
        for i, mark in zip(number, dashes):
            is_wall[i] = mark.length_cm > LONGEST_ALONE_CM
        dashes = [mark for i, mark in zip(number, dashes) if not is_wall[i]]
    return dashes, is_wall[labels]


def _sides_beside(mark: Dash, line: np.ndarray, half_lane_cm: float) -> int:
    """On how many sides of the mark is there a line about half a lane away from it?"""
    if len(line) == 0:
        return 0
    away = line - mark.center
    side = away @ np.array([-mark.direction[1], mark.direction[0]])
    side = side[np.abs(away @ mark.direction) < mark.length_cm / 2 + TOUCHING_CM]
    side = side[(np.abs(side) > half_lane_cm - WIDTH_TOLERANCE_CM)
                & (np.abs(side) < NEAR_BORDER * half_lane_cm)]
    return int((side > 0).any()) + int((side < 0).any())


def _ends(dash: Dash) -> np.ndarray:
    return dash.center + np.outer([-0.5, 0.5], dash.direction) * dash.length_cm


def _join_broken_walls(dashes: list[Dash], walls: np.ndarray) -> tuple[list[Dash], np.ndarray]:
    """A short mark in line with a wall that nearly touches it is a piece of that wall.

    A center dash can be as near to a wall in a badly drawn bend, but beside it, not in line.
    """
    joined = walls.astype(np.uint8)
    rows, columns = np.nonzero(walls)
    ink = BirdsEyeView.to_floor(np.column_stack([columns, rows])[::INK_STRIDE])
    waiting = [(dash, _ends(dash)) for dash in dashes]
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


def _goes_on(ends: np.ndarray, ink: np.ndarray, max_gap_cm: float = MAX_WALL_GAP_CM) -> bool:
    """Does the mark between these two ends point at other ink just past one of them?"""
    if len(ink) == 0:
        return False
    away = ink - ends[:, None]
    distance = np.linalg.norm(away, axis=2)
    side, nearest = np.unravel_index(distance.argmin(), distance.shape)
    gap = distance[side, nearest]
    if gap >= max_gap_cm:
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
        places = np.full((1, 2), 99.0)
        labels = np.zeros(clear.shape, int)
        at_end = np.ones(clear.shape, bool)
    else:
        wall_cm, labels = cv2.distanceTransformWithLabels(
            clear, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        wall_cm = wall_cm / CELLS_PER_CM
        wall_rows, wall_columns = np.nonzero(clear == 0)
        places = np.full((labels.max() + 1, 2), 99.0)
        places[labels[wall_rows, wall_columns]] = np.column_stack(
            [FAR_CM - wall_rows / CELLS_PER_CM, wall_columns / CELLS_PER_CM - HALF_WIDTH_CM])
        at_end = _wall_ends(clear == 0)[wall_rows, wall_columns]
        is_end = np.zeros(len(places), bool)
        is_end[labels[wall_rows, wall_columns]] = at_end
        at_end = is_end[labels]
    no_dash = np.ones(clear.shape, np.uint8)
    for dash in dashes:
        start, end = np.round(BirdsEyeView.to_pixels(_ends(dash)) / shrink).astype(int).tolist()
        cv2.line(no_dash, start, end, 0)
    dash_cm = np.full(clear.shape, 99.0, np.float32) if no_dash.all() else \
        cv2.distanceTransform(no_dash, cv2.DIST_L2, 5) / CELLS_PER_CM
    return _LineMap(wall_cm, places, labels, at_end, dash_cm)


@dataclass(frozen=True)
class _Borders:
    """The borders beside a row of dashes. The road can be wider in a bend, and this tells it."""

    gaps: np.ndarray            # left and right: from each row point to the border, inf if none
    beside: np.ndarray          # for each border point, the nearest point of the row
    side: np.ndarray            # and on which side of the row it is: 0 left, 1 right

    def share(self) -> float:
        """How much of the row has a border beside it, not too near and not too far."""
        return float(np.isfinite(self.gaps).any(0).mean()) if self.gaps.size else 0.0

    def middle_cm(self, usual_cm: float) -> np.ndarray:
        """For each border point, how far the middle of the road is from it."""
        filled = []
        for gaps in self.gaps:
            seen = np.isfinite(gaps)
            filled.append(np.where(seen, gaps, np.median(gaps[seen]) if seen.any() else usual_cm))
        return np.stack(filled)[self.side, self.beside]


def _borders_beside(row: np.ndarray, walls: np.ndarray, half_cm: float) -> _Borders:
    gaps = np.full((2, len(row)), np.inf)
    if len(row) < 2:
        return _Borders(gaps, np.zeros(len(walls), int), np.zeros(len(walls), int))
    away = walls[:, None] - row
    distance = np.linalg.norm(away, axis=2)
    beside = distance.argmin(1)
    side = ((away[np.arange(len(away)), beside] * _right_of(row)[beside]).sum(1) > 0).astype(int)
    for i in (0, 1):
        if (side == i).any():
            gap = distance[side == i].min(0)
            believable = (gap > half_cm - WIDTH_TOLERANCE_CM) & (gap < WIDEST * half_cm)
            gaps[i, believable] = gap[believable]
    return _Borders(gaps, beside, side)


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


def _cost_map(lines: _LineMap, half_cm: np.ndarray) -> np.ndarray:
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


def _walk(lines: _LineMap, cost: np.ndarray, half_cm: np.ndarray,
          row: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Walk on from the end of a row of dashes. Without one: walk ahead from several places
    around the car at once, and keep the best walk.

    Returns the path and, for each of its points, whether a dash is there.
    """
    if row is not None:
        x, y = row[-1] - row[-3]
        place, sides, turns = row[-1:], np.zeros(1), np.arctan2([y], [x])
    else:
        sides, turns = (a.ravel() for a in np.meshgrid(START_SIDES_CM, START_TURNS))
        place = np.column_stack([np.full(len(sides), START_FORWARD_CM), sides])
        alive = _reachable(cost, place)
        place, sides, turns = place[alive], sides[alive], turns[alive]
    if len(place) == 0:
        return np.empty((0, 2)), np.empty(0, bool)
    walkers = np.arange(len(sides))
    alive = np.ones(len(sides), bool)
    blind = np.zeros(len(sides), int)
    started = np.full(len(sides), row is not None)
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
        wall = lines.walls[lines.wall_id[rows, columns]]
        along = np.abs(((wall - place) * ahead).sum(1))
        error = np.abs(lines.wall_cm - half_cm)[rows, columns]
        on_dash = alive & (lines.dash_cm[rows, columns] < 0.5)
        beside = (along < MAX_ALONG_CM) & ~lines.at_end[rows, columns] & (error < MAX_WALL_COST)
        # The first wall beside the path must have the path and the car on the same side.
        same_side = ((CAR_MIDDLE - wall) * (place - wall)).sum(1) > 0
        alive &= started | ~beside | same_side
        started |= alive & beside               # dashes alone are not a road
        supported = alive & (on_dash | (started & beside))
        blind = np.where(supported, 0, blind + started)
        alive &= (blind <= MAX_BLIND_STEPS) & (started | (len(places) < MAX_START_STEPS))
        score += np.where(supported, 1 - np.minimum(price[walkers, best], 9) / 4,
                          -BLIND_COST * ~started)
        places.append(place)
        seen.append(supported)
        dash_seen.append(on_dash)
        if not alive.any():
            break
    winner = int(np.where(started, score, -np.inf).argmax())
    used = np.nonzero(np.array(seen)[:, winner])[0]
    if len(used) == 0 or not started[winner]:
        return np.empty((0, 2)), np.empty(0, bool)
    keep = slice(used[0], used[-1] + 1)
    return _smooth(np.array(places)[keep, winner]), np.array(dash_seen)[keep, winner]


def _rows_behind_border(dashes: list[Dash], lines: _LineMap, walls: np.ndarray,
                        half_lane_cm: float) -> list[list[Dash]]:
    """Center lines of roads that the car is not on, the nearest first.

    Exactly one border lies between the car and such a row, about half a lane before it.
    """
    rows, waiting = [], sorted(dashes, key=lambda dash: np.linalg.norm(dash.center - CAR_NOSE))
    while waiting:
        dash = waiting.pop(0)
        row, column, _ = _cells(dash.center, lines.wall_cm.shape)
        to_border_cm = lines.wall_cm[row, column]
        if _walls_between(walls, CAR_NOSE, dash.center) != 1 \
                or not half_lane_cm - WIDTH_TOLERANCE_CM < to_border_cm < NEAR_BORDER * half_lane_cm:
            continue
        ahead = _follow(dash, dashes, walls)
        rest = [d for d in dashes if all(d.center is not used.center for used in ahead)]
        found = _turned(_follow(_turned([dash])[0], rest, walls)[1:]) + ahead
        waiting = [d for d in waiting if all(d.center is not used.center for used in found)]
        if len(found) >= MIN_ROAD_DASHES:
            rows.append(found)
    return rows


def _our_way(rows: list[list[Dash]], known: np.ndarray | None) -> list[Dash]:
    """The row that is nearest to the road we know, in the direction in which that goes. If we know
    none: the row nearest to the car, in the direction that needs the smaller turn."""
    if not rows:
        return []
    row, way = rows[0], np.array([1.0, 0.0])
    if known is not None and len(known) >= 2:
        away = [_distances(row, known) for row in rows]
        off_cm = np.array([distance.min(1).mean() for distance in away])
        ours = int((off_cm < off_cm.min() + SAME_ROAD_CM).argmax())     # two rows can be parts of one road
        row, nearest = rows[ours], int(away[ours].min(0).argmin())
        way = known[min(nearest + 1, len(known) - 1)] - known[max(nearest - 1, 0)]
    path = _along_dashes(row)
    here = int(np.linalg.norm(path - CAR_NOSE, axis=1).argmin())
    if (path[min(here + 1, len(path) - 1)] - path[max(here - 1, 0)]) @ way < 0:
        row = _turned(row)
    return row


def _distances(row: list[Dash], path: np.ndarray) -> np.ndarray:
    return np.linalg.norm(np.array([dash.center for dash in row])[:, None] - path, axis=2)


def _turned(row: list[Dash]) -> list[Dash]:
    """The same dashes, passed the other way."""
    return [Dash(dash.center, -dash.direction, dash.length_cm) for dash in reversed(row)]


def _along_dashes(chain: list[Dash]) -> np.ndarray:
    """A path with a point every cm, from the first dash of the chain to the last."""
    if not chain:
        return np.empty((0, 2))
    ends = np.vstack([_ends(dash) for dash in chain])
    length = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(ends, axis=0), axis=1))])
    places = np.arange(0, length[-1], STEP_CM)
    return _smooth(np.column_stack([np.interp(places, length, ends[:, i]) for i in (0, 1)]))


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
    if not pair.any():
        return center
    shift = ((right_cm[pair] - left_cm[pair]) / 2).clip(-MAX_SHIFT_CM, MAX_SHIFT_CM)
    shift = np.interp(np.arange(len(center)), np.nonzero(pair)[0], shift)
    return _smooth(center + shift[:, None] * _right_of(center))


def _confidence(center: np.ndarray, left_cm: np.ndarray, right_cm: np.ndarray,
                dash_seen: np.ndarray, half_cm: float, on_dashes: bool) -> float:
    """High for a long piece of road of the right width with both borders in view.

    on_dashes: the path was found along the dashes. They show the middle also where the road is
    wider or narrower than usual, so one border that is not much too near is enough.
    """
    sides = np.stack([left_cm, right_cm])
    seen = np.isfinite(sides)
    if on_dashes:
        too_near = np.maximum(half_cm - WIDTH_TOLERANCE_CM - sides, 0)
        error = np.where(seen, too_near, MAX_WIDTH_ERROR_CM).min(0)
        error[~seen.any(0)] = 0                      # no_wall already lowers the score there
    else:
        error = np.abs(np.where(seen, sides, half_cm) - half_cm).max(0)
    one_wall = np.where(dash_seen, ONE_WALL_AND_DASH_SCORE, ONE_WALL_SCORE)
    no_wall = np.where(dash_seen, DASH_SCORE, 0.0)
    proof = np.where(seen.all(0), 1.0, np.where(seen.any(0), one_wall, no_wall))
    fit = (1 - error / MAX_WIDTH_ERROR_CM).clip(0, 1)
    length = np.linalg.norm(np.diff(center, axis=0), axis=1).sum()
    return float(min(1.0, length / CONFIDENT_LENGTH_CM) * (proof * fit).mean())


def _paint(center: np.ndarray, sides: list[np.ndarray], walls: np.ndarray, roi: np.ndarray,
           half_cm: float) -> np.ndarray:
    """The road region: a brush of one lane width along the path, cut off at the walls.

    sides: the areas between the path and the borders that are seen. The road can be wider there.
    """
    brush = np.zeros(walls.shape, np.uint8)
    line = np.round(BirdsEyeView.to_pixels(center)).astype(np.int32)
    cv2.polylines(brush, [line], False, 1, round(2 * half_cm * PX_PER_CM))
    for side in sides:
        if len(side) >= 4:
            cv2.fillPoly(brush, [np.round(BirdsEyeView.to_pixels(side)).astype(np.int32)], 1)
    region = (brush > 0) & roi & ~walls
    # Keep the largest piece: slivers behind a wall are not our road.
    x, y, w, h = cv2.boundingRect(brush)
    part = region[y:y + h, x:x + w]
    count, labels, stats, _ = cv2.connectedComponentsWithStats(part.astype(np.uint8),
                                                               connectivity=4)
    if count > 1:
        region[y:y + h, x:x + w] = labels == 1 + stats[1:, cv2.CC_STAT_AREA].argmax()
    return region


def _color_changes(flat: np.ndarray, visible: np.ndarray, center: np.ndarray, left_cm: np.ndarray,
                   right_cm: np.ndarray) -> bool:
    """Is there a sudden change of color between the middle of the road and one of the walls?"""
    normal, steps = _right_of(center), 0.0
    for sign, wall_cm in ((-1, left_cm), (1, right_cm)):
        by_wall = np.isfinite(wall_cm) & (wall_cm > BESIDE_DASH_CM + BESIDE_WALL_CM)
        share = np.linspace(0, 1, COLOR_SAMPLES)[:, None]
        offsets = BESIDE_DASH_CM + share * (wall_cm[by_wall] - BESIDE_WALL_CM - BESIDE_DASH_CM)
        places = center[by_wall] + sign * offsets[..., None] * normal[by_wall]
        inside = _inside(visible, places.reshape(-1, 2)).reshape(offsets.shape).all(0)
        if not inside.any():
            continue
        columns, rows = _pixels(places[:, inside].reshape(-1, 2))
        colors = flat[rows, columns].astype(int).reshape(COLOR_SAMPLES, -1, 3)
        colors = np.concatenate([colors[:1], colors, colors[-1:]])
        colors = np.median([colors[:-2], colors[1:-1], colors[2:]], axis=0)    # no thin lines
        change = np.abs(colors[2:] - colors[:-2]).max(axis=(0, 2))
        steps = max(steps, np.mean(change > MAX_COLOR_STEP))
    return bool(steps >= MAX_OFF_SHEET_SHARE)
