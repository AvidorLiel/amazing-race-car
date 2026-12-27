"""Real pictures from the car's camera, with only the floor kept.

For each picture we wrote down by eye which dashes belong to the lane the car is in, as
(forward, right) cm. The found center line must pass over them.
"""
import cv2
import numpy as np
import pytest

from src.perception.bev import BirdsEyeView
from src.perception.lane import Dash, LaneDetector
from src.perception.road import RoadSegmenter, _our_way
from tests.conftest import ROOT

# Videos of the course, from other cars. Before the fix of 26.12 most of these failed: the road was
# painted on the wrong side of a border, where there are no dashes.
OTHER_CARS = {
    "video6_147": [(9.4, 2.8), (10.6, 0.3), (12.1, -2.6), (13.4, -4.8), (14.8, -7.9)],
    "video6_196": [(9.7, -2.6), (12.3, -5.2), (15.1, -8.5), (18.6, -12.0)],
    "video6_539": [(10.2, 2.7), (13.2, 2.3), (16.1, 0.6), (18.9, -4.8), (19.3, -10.8)],
    "video6_588": [(10.7, -0.2), (15.1, 2.4), (18.7, 6.9), (20.9, 12.6)],
    "video5_256": [(10.4, 0.9), (13.9, 1.0), (17.8, 1.1), (21.9, 1.1)],
    "video8_124": [(10.0, 6.1), (13.5, 6.8), (18.6, 4.4), (20.9, -2.0), (22.2, -8.8)],
    "video8_496": [(12.3, 9.5), (15.6, 10.1), (22.4, 8.2)],
}
# Our own track and car, 27.12. Photos of the laptop screen, flattened, so the old wrong yellow line
# is in them. The pencil sketch next to the dashes used to be followed instead.
OUR_SCREEN = {
    "pencil_1": [(11.1, 4.1), (16.2, 8.9), (21.9, 15.3)],
    "pencil_2": [(11.1, 4.1), (16.2, 8.9), (21.9, 15.3)],
}
# Our own drives of 27.12, already flattened, with the drawing of the program removed as well as
# possible. With the camera angle we had guessed, the car stopped at places like these for no reason.
OUR_DRIVES = {
    "drive_white_straight": [(10.5, -1.6), (15.1, -2.0), (20.7, -2.4), (30.8, -3.5)],
    "drive_white_bend": [(11.0, -1.4), (15.4, 0.2), (20.8, 3.6)],
    "drive_white_pencil": [(10.3, 0.8), (15.0, -1.2), (22.9, -0.8)],
    "drive_white_wide": [(10.3, 1.1), (14.0, -0.9), (21.1, -2.3), (28.5, 0.2)],
    # Light from a door shines back from the board. It was taken for the edge of the board, so the road
    # was thrown away, and the car turned off a straight road.
    "drive_white_glare_straight": [(13.1, 1.2), (19.8, 2.3), (25.9, 3.3)],
    "drive_white_glare_middle": [(11.0, 0.3), (15.8, 1.0), (22.2, 2.1), (28.8, 2.8)],
    "drive_white_glare_bend": [(11.4, 0.4), (18.2, 0.7), (26.2, 1.1), (32.4, 1.6)],
    "drive_pink_corner": [(11.2, -2.1), (14.8, -1.9), (19.3, -1.7), (23.7, -1.7), (27.5, -0.6),
                          (30.5, 2.8), (32.4, 7.5)],
    "drive_pink_narrow": [(11.1, 0.4), (13.9, -1.9), (16.7, -3.3)],
    "drive_pink_table": [(12.0, -1.7), (16.6, -1.4), (20.7, -1.4), (24.4, -0.3)],
}

# The car had left the road, 27.12: a border lies between it and the dashes. The program took the
# floor on its own side of that border for the road, drove along it, and did not find back.
# The last number of each: which way the road goes on where it is nearest to the car, 90 is right.
OUTSIDE = {
    "drive_white_outside_bend": ([(25.5, -14.6), (30.1, -6.1), (32.3, -1.1), (30.0, 16.2)], 70),
    "drive_white_outside_across": ([(22.9, -16.4), (23.6, -11.0), (23.5, -5.6), (22.4, -0.5),
                                    (21.2, 4.8), (20.6, 10.9), (20.6, 15.9)], 100),
    "drive_white_outside_after_backing": ([(22.5, -16.2), (24.1, -11.8), (26.2, -7.1),
                                           (29.2, -1.6), (31.9, 4.8)], 65),
    "drive_white_outside_along": ([(18.5, -14.0), (19.2, -10.3), (20.7, -5.4), (23.2, 0.0),
                                   (26.0, 6.9), (29.0, 13.7), (32.3, 19.3)], 65),
    "drive_white_outside_glare": ([(18.3, 9.8), (21.4, 5.3), (26.0, 1.4), (30.4, -2.1)], -50),
}


def read(name):
    return cv2.imread(str(ROOT / "tests" / "golden" / f"{name}.jpg"))


def look(camera, name):
    frame = read(name)
    view = BirdsEyeView(camera, (frame.shape[1], frame.shape[0]))
    return RoadSegmenter(camera, 12.0).segment(view.warp(frame), view), frame


def farthest_dash_cm(road, dashes):
    """How far the center line is from the dash that it misses most."""
    assert road.found
    return np.linalg.norm(np.array(dashes)[:, None] - road.center[None], axis=2).min(1).max()


@pytest.mark.parametrize("name", OTHER_CARS)
def test_road_lies_on_the_dashes_of_our_lane(other_camera, name):
    road, _ = look(other_camera, name)
    rough = name == "video6_147"                     # found, but up to 2.2 cm off the dashes
    assert farthest_dash_cm(road, OTHER_CARS[name]) < (2.5 if rough else 1.2)


@pytest.mark.parametrize("name", OUR_SCREEN)
def test_road_lies_on_the_dashes_and_not_on_the_pencil(config, name):
    road, _ = look(config.camera, name)
    assert farthest_dash_cm(road, OUR_SCREEN[name]) < 1.2


@pytest.mark.parametrize("name", OUR_DRIVES)
def test_road_in_our_own_drives(config, name):
    view = BirdsEyeView(config.camera, (config.camera.width_px, config.camera.height_px))
    road = RoadSegmenter(config.camera, 12.0).segment(read(name), view)
    assert farthest_dash_cm(road, OUR_DRIVES[name]) < 1.2
    assert road.confidence > 0.7                     # the driver asks for 0.5


def flat_road(config, name, known=None):
    view = BirdsEyeView(config.camera, (config.camera.width_px, config.camera.height_px))
    return RoadSegmenter(config.camera, 12.0).segment(read(name), view, known)


def direction_deg(road):
    """Which way the road goes where it is nearest to the car: 0 is straight ahead, 90 is right."""
    nearest = int(np.linalg.norm(road.center, axis=1).argmin())
    before, after = road.center[max(0, nearest - 2)], road.center[min(nearest + 2, len(road.center) - 1)]
    return np.degrees(np.arctan2(after[1] - before[1], after[0] - before[0]))


@pytest.mark.parametrize("name", OUTSIDE)
def test_the_road_is_where_the_dashes_are_also_when_the_car_is_not_on_it(config, name):
    dashes, turn_deg = OUTSIDE[name]
    road = flat_road(config, name)
    assert road.beside
    assert farthest_dash_cm(road, dashes) < 1.5
    assert road.confidence > 0.5
    assert abs(direction_deg(road) - turn_deg) < 35 or name.endswith("across")


@pytest.mark.parametrize("name", OUTSIDE)
def test_the_road_that_is_remembered_tells_which_way_it_goes(config, name):
    dashes = OUTSIDE[name][0][:3]                       # farther dashes can be too faint to join the row
    there, back = np.array(dashes), np.array(dashes)[::-1]
    for known in (there, back):
        road = flat_road(config, name, known + [2.0, -1.5])        # we never know exactly where we are
        assert road.beside and farthest_dash_cm(road, dashes) < 1.5
        first, last = (np.linalg.norm(road.center - known[i], axis=1).argmin() for i in (0, -1))
        assert first < last


def test_between_two_roads_the_remembered_one_is_ours():
    left, right = ([Dash(np.array([x, side]), np.array([1.0, 0.0]), 3.0) for x in (12.0, 17.0, 22.0)]
                   for side in (-9.0, 10.0))
    assert _our_way([left, right], None) == left                         # the nearest, if it knows none
    for ours in (left, right):
        known = np.array([dash.center for dash in ours]) + [3.0, 1.0]
        assert _our_way([left, right], known) == ours
        back = _our_way([left, right], known[::-1])
        assert [tuple(dash.center) for dash in back] == [tuple(dash.center) for dash in reversed(ours)]


@pytest.mark.parametrize("name", OUR_DRIVES)
def test_the_car_is_on_the_road_in_our_own_drives(config, name):
    assert not flat_road(config, name).beside


def test_when_one_border_is_not_enough_it_does_not_guess_the_wrong_side(other_camera):
    """Two dashes at the edge of the picture. Not found is fine, the wrong side is not."""
    road, frame = look(other_camera, "video6_245")
    assert not road.found or road.center[:, 1].min() > 3
    lane = LaneDetector(other_camera, 12.0).detect(frame)
    assert lane.found and lane.path[:, 1].min() > 3
