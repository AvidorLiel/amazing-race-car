"""Road segmentation checked against the simulator's true line. Only tests may read that truth."""
import itertools
from dataclasses import replace

import cv2
import numpy as np
import pytest

from src.core.types import Pose
from src.perception.bev import BirdsEyeView
from src.perception.road import RoadSegmenter
from src.perception.road_overlay import draw_road
from src.sim.camera import GroundCamera
from src.sim.pencil import pencil_sketch
from src.sim.simulator import Simulator
from src.sim.track import load_track, random_variation
from tests.conftest import ROOT

PX_PER_CM = 20
AHEAD_CM = 65.0
STRAIGHT = 60
U_TURNS = (range(340, 480, 10), range(800, 920, 10))


class Bench:
    """Renders one sheet and measures how far the found center is from the true line."""

    def __init__(self, camera, track, sheet=None):
        self.track = track
        self.sheet = track.render(PX_PER_CM) if sheet is None else sheet
        self.ground = GroundCamera(camera)
        self.view = BirdsEyeView(camera, (camera.width_px, camera.height_px))
        self.segmenter = RoadSegmenter(camera, 12.0)

    def pose(self, index, side_cm=0.0, turn_deg=0.0):
        heading = self.track.headings[index]
        right = np.array([-np.sin(heading), np.cos(heading)])
        x, y = self.track.centerline[index] + side_cm * right
        return Pose(float(x), float(y), float(heading + np.radians(turn_deg)))

    def frame(self, pose):
        return self.ground.render(self.sheet, PX_PER_CM, pose)

    def road(self, pose):
        return self.segmenter.segment(self.view.warp(self.frame(pose)), self.view)

    def truth(self, index, pose):
        """The true line from just behind the car to well ahead, seen from the car."""
        steps = np.arange(-20, round(AHEAD_CM / self.track.step_cm))
        points = self.track.centerline[(index + steps) % len(self.track.centerline)]
        step = points - pose.position()
        return np.column_stack([step @ pose.forward(), step @ pose.right()])

    def error(self, index, side_cm=0.0, turn_deg=0.0):
        """Worst distance of a center point from the true line of this lane, inf if not found."""
        pose = self.pose(index, side_cm, turn_deg)
        road = self.road(pose)
        if not road.found:
            return np.inf
        return gaps(road.center, self.truth(index, pose)).max()


def gaps(points, line):
    return np.linalg.norm(points[:, None] - line[None], axis=2).min(1)


def share(errors, limit_cm):
    return np.mean(np.array(errors) <= limit_cm)


def erase(track, places, length_cm, side):
    """The sheet with pieces of one wall wiped out."""
    sheet = track.render(PX_PER_CM)
    for index in places:
        heading = track.headings[index]
        right = np.array([-np.sin(heading), np.cos(heading)])
        spot = track.centerline[index] + side * right * track.lane_width_cm / 2
        box = (tuple(map(float, spot * PX_PER_CM)),
               (length_cm * PX_PER_CM, 1.2 * PX_PER_CM), float(np.degrees(heading)))
        cv2.fillConvexPoly(sheet, np.round(cv2.boxPoints(box)).astype(int), (150, 100, 208))
    return sheet


def slow_noise(rng, count, every, low, high):
    """Random values that change smoothly along a closed line."""
    knots = rng.uniform(low, high, max(4, count // every))
    return np.interp(np.arange(count), np.linspace(0, count, len(knots) + 1),
                     np.append(knots, knots[0]))


def hand_drawn(track, seed, dashes=True, borders=False):
    """A badly drawn sheet.

    dashes: 0.8-8 cm long, 0.3-6 cm apart, up to 1 cm off the middle, and none for 30 cm.
    borders: wobble by 0.3 cm, 0.2-1.0 cm thick, with a hole of 1-3 cm about every 25 cm.
    """
    rng = np.random.default_rng(seed)
    ink = (35, 22, 28)
    sheet = np.full((track.size_cm[1] * PX_PER_CM, track.size_cm[0] * PX_PER_CM, 3),
                    (150, 100, 208), np.uint8)
    outlines, _ = cv2.findContours(track.lane_mask(PX_PER_CM), cv2.RETR_CCOMP,
                                   cv2.CHAIN_APPROX_NONE)
    for outline in outlines:
        line = outline[::5, 0].astype(float)
        count, hole = len(line), np.zeros(len(line), bool)
        thick = np.full(count, 0.35)
        if borders:
            line += PX_PER_CM * np.stack([slow_noise(rng, count, 12, -0.3, 0.3)
                                          for _ in range(2)], axis=1)
            thick = slow_noise(rng, count, 25, 0.2, 1.0)
            for start in range(0, count, 100):
                hole[start:start + rng.integers(4, 13)] = True
        for i in np.nonzero(~hole)[0]:
            ends = np.round([line[i], line[(i + 1) % count]]).astype(int).tolist()
            cv2.line(sheet, ends[0], ends[1], ink, max(1, round(thick[i] * PX_PER_CM)))
    if dashes:
        i, empty = 0, int(rng.integers(0, 1000))
        while i < len(track.centerline):
            length = round(rng.uniform(0.8, 8.0) / track.step_cm)
            heading = track.headings[i]
            aside = rng.uniform(-1, 1) * np.array([-np.sin(heading), np.cos(heading)])
            line = np.round((track.centerline[i:i + length] + aside) * PX_PER_CM).astype(int)
            if not empty - length <= i <= empty + 30 / track.step_cm:
                cv2.polylines(sheet, [line.reshape(-1, 1, 2)], False, ink, 7)
            i += length + round(rng.uniform(0.3, 6.0) / track.step_cm)
    return sheet


@pytest.fixture(scope="module")
def half_camera(config):
    c = config.camera
    return replace(c, width_px=640, height_px=360, fx_px=c.fx_px / 2, fy_px=c.fy_px / 2,
                   cx_px=c.cx_px / 2, cy_px=c.cy_px / 2)


@pytest.fixture(scope="module")
def bench(half_camera, track):
    return Bench(half_camera, track)


@pytest.fixture(scope="module")
def bare_track(track):
    return replace(track, dash_length_cm=(0.01, 0.01), dash_gap_cm=(400, 400))


@pytest.fixture(scope="module")
def full(config, track):
    return Bench(config.camera, track)


def test_straight_road_has_center_edges_and_region(bench):
    pose = bench.pose(STRAIGHT)
    road = bench.road(pose)
    assert road.found and road.confidence > 0.8
    assert np.abs(road.center[:, 1]).max() < 0.5
    assert (np.diff(road.center[:, 0]) > 0).all()                      # nearest first
    assert np.abs(road.left[:, 1] + 6).max() < 0.7
    assert np.abs(road.right[:, 1] - 6).max() < 0.7
    assert road.mask.dtype == bool and road.mask.shape == bench.view.visible.shape
    assert not (road.mask & ~bench.view.visible).any()
    rows, columns = np.nonzero(road.mask)
    floor = bench.view.to_floor(np.column_stack([columns, rows]))
    assert np.abs(floor[:, 1]).max() < 6.6
    assert np.ptp(floor[:, 0]) > 8


@pytest.mark.parametrize("theme", ["pink", "white"])
@pytest.mark.parametrize("backwards", [False, True])
def test_road_is_found_before_the_car_moves(config, half_camera, track, theme, backwards):
    """The very first frames at the start line, as the dashboard's simulated car sends them."""
    track = replace(track.reversed() if backwards else track, theme=theme)
    sim = Simulator(replace(config, camera=half_camera), track)
    view = BirdsEyeView(half_camera, (half_camera.width_px, half_camera.height_px))
    segmenter = RoadSegmenter(half_camera, 12.0)
    truth = Bench(half_camera, track).truth(0, sim.ground_truth().pose)
    for _ in range(4):
        road = segmenter.segment(view.warp(sim.read()[1]), view)
        assert road.found and road.confidence > 0.5      # the driver asks for 0.5
        assert gaps(road.center, truth).max() < 1.0


@pytest.mark.parametrize("backwards", [False, True])
@pytest.mark.parametrize("theme", ["pink", "white"])
def test_center_is_right_all_around_the_track(half_camera, track, theme, backwards):
    track = replace(track.reversed() if backwards else track, theme=theme)
    bench = Bench(half_camera, track)
    errors = [bench.error(i) for i in range(0, len(track.centerline), 15)]
    assert share(errors, 1.0) >= 0.90
    assert share(errors, 2.5) >= 0.97


@pytest.mark.parametrize("backwards", [False, True])
def test_road_that_gets_wider_in_the_bends(half_camera, white_track, backwards):
    """Found on our white track, 27.12: where the road is 18 cm wide instead of 12, the code went
    on half a usual lane from the outer border, 4 cm beside the dashes, and the car stopped."""
    track = white_track.reversed() if backwards else white_track
    bench = Bench(half_camera, track)
    indexes = range(0, len(track.centerline), 15)
    errors = [bench.error(i) for i in indexes]
    assert share(errors, 1.5) >= 0.80                                  # it was 0.55
    assert share(errors, 2.5) >= 0.88                                  # it was 0.65
    sure = [bench.road(bench.pose(i)).confidence for i in indexes]
    assert np.mean(np.array(sure) >= 0.4) >= 0.92                      # it was 0.77


@pytest.mark.parametrize("indexes", U_TURNS)
def test_u_turns(bench, indexes):
    errors = [bench.error(i) for i in indexes]
    assert share(errors, 1.0) >= 0.85
    assert share(errors, 2.5) == 1.0


def test_full_resolution(full):
    errors = [full.error(i) for i in range(0, 1241, 40)]
    assert share(errors, 1.0) >= 0.90


@pytest.mark.parametrize("side_cm, turn_deg", [(-3, 0), (3, 0), (0, -15), (0, 15), (2, -10),
                                               (-2, 10)])
def test_car_that_is_not_centered(bench, side_cm, turn_deg):
    errors = [bench.error(i, side_cm, turn_deg) for i in range(0, 1241, 40)]
    assert share(errors, 1.5) >= 0.85


@pytest.mark.parametrize("seed", range(4))
def test_other_sheets(half_camera, track, seed):
    other = random_variation(track, seed)
    bench = Bench(half_camera, other)
    errors = [bench.error(i) for i in range(0, len(other.centerline), 30)]
    assert share(errors, 1.5) >= 0.85


def test_without_dashes_the_walls_are_enough(half_camera, bare_track):
    bench = Bench(half_camera, bare_track)
    errors = [bench.error(i) for i in range(0, 1241, 25)]
    assert share(errors, 1.0) >= 0.85


@pytest.mark.parametrize("borders", [False, True])
@pytest.mark.parametrize("seed", [0, 1])
def test_badly_drawn_lines(half_camera, track, seed, borders):
    """Uneven, crooked, very long, touching and missing dashes, then also ragged borders."""
    bench = Bench(half_camera, track, hand_drawn(track, seed, borders=borders))
    errors = [bench.error(i) for i in range(0, 1241, 30)]
    assert share(errors, 1.5) >= (0.85 if borders else 0.93)


class FineBench(Bench):
    """Every camera pixel sees the average of the floor it covers, as in a real camera, not one point.

    It matters here: far away a pencil line is much thinner than a pixel.
    """

    def __init__(self, camera, track, sheet=None, times=3):
        super().__init__(camera, track, sheet)
        self.size = camera.width_px, camera.height_px
        finer = {name: times * getattr(camera, name) for name in
                 ("width_px", "height_px", "fx_px", "fy_px", "cx_px", "cy_px")}
        self.ground = GroundCamera(replace(camera, **finer))

    def frame(self, pose):
        return cv2.resize(super().frame(pose), self.size, interpolation=cv2.INTER_AREA)


@pytest.mark.parametrize("theme", ["pink", "white"])
def test_pencil_sketch_under_the_marker(config, track, theme):
    """Found on our own track: the pencil glued the dashes into a border, and the car stopped."""
    track = replace(track, theme=theme)
    bench = FineBench(config.camera, track, pencil_sketch(track, PX_PER_CM, seed=0))
    errors = [bench.error(i) for i in range(5, 1241, 40)]
    assert share(errors, 1.0) >= 0.90
    assert share(errors, 2.5) >= 0.95


def test_long_dash_is_not_a_border(half_camera, bare_track):
    """One 8 cm mark in the middle of the road, 1 cm off, right ahead of the car."""
    sheet = bare_track.render(PX_PER_CM)
    line = np.round((bare_track.centerline[100:132] + [1.0, 0.0]) * PX_PER_CM).astype(int)
    cv2.polylines(sheet, [line.reshape(-1, 1, 2)], False, (35, 22, 28), 7)
    bench = Bench(half_camera, bare_track, sheet)
    road = bench.road(bench.pose(60))
    assert np.abs(road.center[:, 1]).max() < 0.5
    assert np.abs(road.left[:, 1] + 6).max() < 0.7
    assert np.abs(road.right[:, 1] - 6).max() < 0.7


def look_at(camera, lines, shade=0):
    """The road in a flat picture, drawn from marker lines given as (forward, right) in cm.

    shade: how much darker the sheet gets from the left edge of the picture to the right one.
    """
    view = BirdsEyeView(camera, (camera.width_px, camera.height_px))
    flat = np.full((*view.visible.shape, 3), 210.0)
    flat -= np.linspace(0, shade, flat.shape[1])[None, :, None]
    flat = flat.astype(np.uint8)
    for line in lines:
        points = np.round(BirdsEyeView.to_pixels(np.array(line, float))).astype(np.int32)
        cv2.polylines(flat, [points], False, (28, 22, 35), 5)
    segmenter = RoadSegmenter(camera, 12.0)
    return segmenter.segment(flat, view), segmenter.dashes


def borders(left_cm, right_cm):
    return [[(7, -left_cm), (38, -left_cm)], [(7, right_cm), (38, right_cm)]]


def test_long_dashes_that_end_in_the_picture_are_dashes(config):
    """On our white board some are 7 cm long. Taken for a border, they moved the road aside."""
    marks = [[(11, 0.5), (18, 0.5)], [(20, 0.5), (27, 0.5)]]
    road, dashes = look_at(config.camera, borders(6, 6) + marks)
    assert len(dashes) == 2
    assert np.abs(road.center[:, 1]).max() < 1.0 and road.confidence > 0.8


def test_far_dashes_that_melt_into_one_long_mark_are_dashes(config):
    marks = [[(10, 0), (13, 0)], [(15, 0), (30, 0)]]
    road, dashes = look_at(config.camera, borders(6, 6) + marks)
    assert len(dashes) == 2
    assert np.abs(road.center[:, 1]).max() < 0.7 and road.confidence > 0.8


def test_a_border_with_holes_is_not_a_row_of_dashes(config):
    """Its pieces are as long as dashes, but on the other side of the lane there is no border."""
    pieces = [[(9, -6), (18, -6)], [(20, -6), (28, -6)]]
    road, dashes = look_at(config.camera, pieces)
    assert dashes == ()
    assert not road.found or np.abs(road.center[:, 1]).max() < 1.0


def test_a_narrow_road_with_dashes_is_trusted(config):
    """In the bends of our pink board the road is 9 cm wide. The trust fell there to 0.2, so the
    car stopped steering in the middle of the bend."""
    marks = [[(10, 0), (12, 0)], [(14, 0), (16, 0)], [(18, 0), (20, 0)], [(22, 0), (24, 0)]]
    road, _ = look_at(config.camera, borders(4.5, 4.5) + marks)
    assert road.confidence > 0.8


def test_the_region_reaches_the_borders_of_a_wide_road(config):
    """In the bends of our white board the road is up to 20 cm wide."""
    marks = [[(10, 0), (12, 0)], [(14, 0), (16, 0)], [(18, 0), (20, 0)], [(22, 0), (24, 0)]]
    road, _ = look_at(config.camera, borders(8, 9) + marks)
    rows, columns = np.nonzero(road.mask)
    ahead, side = BirdsEyeView.to_floor(np.column_stack([columns, rows])).T
    across = side[np.abs(ahead - 20) < 0.5]
    assert across.min() == pytest.approx(-8, abs=0.5)
    assert across.max() == pytest.approx(9, abs=0.5)


def test_shade_is_not_the_edge_of_the_board(config):
    marks = [[(10, 0), (12, 0)], [(14, 0), (16, 0)], [(18, 0), (20, 0)], [(22, 0), (24, 0)]]
    road, _ = look_at(config.camera, borders(6, 6) + marks, shade=130)
    assert road.found and np.abs(road.center[:, 1]).max() < 0.7


def test_the_row_of_dashes_does_not_jump_to_the_next_lane(config):
    """Our last dash is followed by dashes of the next lane, in front and to the left."""
    ours = [[(10, 0), (13, 0)], [(15, 0), (18, 0)]]
    next_lane = [[(23, -7), (26, -7)], [(28, -7), (31, -7)]]
    road, _ = look_at(config.camera, borders(4, 6) + ours + next_lane)
    assert np.abs(road.center[:, 1]).max() < 1.5


def test_one_border_is_enough_but_less_certain(half_camera, bare_track):
    both = Bench(half_camera, bare_track)
    one = Bench(half_camera, bare_track, erase(bare_track, range(0, 300, 8), 3.0, 1))
    pose = both.pose(STRAIGHT)
    road = one.road(pose)
    assert np.abs(road.center[:, 1]).max() < 0.7
    assert len(road.left) >= 5 and len(road.right) == 0
    assert 0.3 < road.confidence < both.road(pose).confidence


def test_dashes_without_borders_are_not_a_road(half_camera, track):
    sheet = replace(track, theme="grey").render(PX_PER_CM)             # only light dashes
    bench = Bench(half_camera, track, 255 - sheet)                     # now dark ones
    assert not bench.road(bench.pose(STRAIGHT)).found


@pytest.mark.parametrize("side", [-1, 1])
def test_gaps_in_a_wall_do_not_leak(half_camera, track, side):
    """The mask must stay in this lane although its wall has 3 cm holes."""
    sheet = erase(track, range(0, 1241, 100), 3.0, side)
    bench = Bench(half_camera, track, sheet)
    errors = [bench.error(i) for i in range(0, 1241, 40)]
    assert share(errors, 1.5) >= 0.85
    for index in (40, 640):
        pose = bench.pose(index)
        rows, columns = np.nonzero(bench.road(pose).mask)
        floor = bench.view.to_floor(np.column_stack([columns, rows]))[::20]
        assert len(floor) > 50
        assert gaps(floor, bench.truth(index, pose)).max() < 7.0


def test_noise_and_blur(bench):
    rng = np.random.default_rng(0)
    for index in (60, 372, 700):
        pose = bench.pose(index)
        frame = cv2.GaussianBlur(bench.frame(pose), (3, 3), 0) + rng.normal(0, 3, (360, 640, 3))
        flat = bench.view.warp(frame.clip(0, 255).astype(np.uint8))
        road = bench.segmenter.segment(flat, bench.view)
        assert gaps(road.center, bench.truth(index, pose)).max() < 1.0


def test_nothing_to_see_is_not_a_road(bench):
    noise = np.random.default_rng(0).integers(0, 256, (360, 640, 3), dtype=np.uint8)
    frames = [np.full((360, 640, 3), level, np.uint8) for level in (0, 130, 255)] + [noise]
    for frame in frames:
        road = bench.segmenter.segment(bench.view.warp(frame), bench.view)
        assert not road.found and road.confidence == 0
        assert not road.mask.any()


@pytest.mark.parametrize("pose", [Pose(-60.0, 50.0, np.pi), Pose(-30.0, 50.0, np.pi / 2),
                                  Pose(-5.0, 50.0, np.pi / 2), Pose(-5.0, 50.0, -np.pi / 2)])
def test_car_off_the_sheet(bench, pose):
    """It is on no road. From close to the sheet it may see one behind a border, and then it says so."""
    road = bench.road(pose)
    assert not road.found or road.beside
    step = bench.track.centerline - pose.position()
    truth = np.column_stack([step @ pose.forward(), step @ pose.right()])
    assert not road.found or gaps(road.center, truth).max() < 1.5


@pytest.mark.parametrize("floor", [(128, 133, 130), (235, 235, 235), (90, 130, 170), (60, 60, 60)],
                         ids=["gray", "white", "wood", "dark"])
def test_the_floor_outside_the_board_is_not_a_road(half_camera, monkeypatch, floor):
    """A border with floor on the other side looks like a road. The car once followed one off the table."""
    monkeypatch.setattr("src.sim.camera.FLOOR_BGR", floor)
    bench = Bench(half_camera, load_track(ROOT / "tracks" / "pink_2.yaml"))
    width, height = bench.track.size_cm
    outside = 0
    for index in range(0, len(bench.track.centerline), 25):
        for side_cm, turn_deg in itertools.product((-9.0, -7.5, 7.5, 9.0), (-35, 0, 35)):
            pose = bench.pose(index, side_cm, turn_deg)
            road = bench.road(pose)
            if road.found and road.confidence >= 0.4:
                forward, right = np.array(pose.forward()), np.array(pose.right())
                x, y = (pose.position() + road.center[:, :1] * forward + road.center[:, 1:] * right).T
                outside += np.mean((x > 0) & (x < width) & (y > 0) & (y < height)) < 0.5
    assert outside <= 1                             # of 492 places


@pytest.mark.parametrize("side_cm", [-6.0, 6.0])
def test_car_on_a_line(bench, side_cm):
    for index in range(20, 1241, 100):
        bench.road(bench.pose(index, side_cm))      # must not raise in bends either
    pose = bench.pose(STRAIGHT, side_cm)
    road = bench.road(pose)                         # the dashes tell on which side the road is
    assert not road.found or gaps(road.center, bench.truth(STRAIGHT, pose)).max() < 1.5


def test_wrong_width_lowers_the_confidence(half_camera, track, bare_track):
    """Unless there are dashes: they show the middle of a wide road too."""
    good = Bench(half_camera, track)
    pose = good.pose(STRAIGHT)
    narrow = Bench(half_camera, track, replace(track, lane_width_cm=7.0).render(PX_PER_CM))
    wide = Bench(half_camera, track, replace(bare_track, lane_width_cm=17.0).render(PX_PER_CM))
    dashed = Bench(half_camera, track, replace(track, lane_width_cm=17.0).render(PX_PER_CM))
    assert narrow.road(pose).confidence < 0.5 * good.road(pose).confidence
    assert wide.road(pose).confidence < 0.8 * good.road(pose).confidence
    assert dashed.road(pose).confidence > 0.7
    assert dashed.error(STRAIGHT) < 1.0


def test_drawing_leaves_the_frame_alone(bench):
    pose = bench.pose(STRAIGHT)
    frame = bench.frame(pose)
    before = frame.copy()
    image = draw_road(frame, bench.road(pose), bench.view)
    assert (frame == before).all()
    assert image.shape == frame.shape and image.dtype == np.uint8
    x, y = bench.view.to_frame(np.array([[14.0, 2.5]]))[0].astype(int)
    changed = image[y, x].astype(int) - frame[y, x]
    assert changed[1] > 20 and changed[2] < 0                          # greener, less red
    assert ((image == (0, 0, 255)).all(2)).sum() > 50                  # red edges


def test_drawing_a_missing_road(bench):
    blank = np.full((360, 640, 3), 130, np.uint8)
    road = bench.segmenter.segment(bench.view.warp(blank), bench.view)
    assert draw_road(blank, road, bench.view).shape == blank.shape
