"""Real pictures from the car's camera (videos of the course), with only the floor kept.

For each picture we wrote down by eye which dashes belong to the lane the car is in, as
(forward, right) cm. The found center line must pass over them. Before the fix of 26.12 most of
these failed: the road was painted on the wrong side of a border, where there are no dashes.
"""
import cv2
import numpy as np
import pytest

from src.perception.bev import BirdsEyeView
from src.perception.lane import LaneDetector
from src.perception.road import RoadSegmenter
from tests.conftest import ROOT

GOLDEN = {
    "video6_147": [(9.4, 2.8), (10.6, 0.3), (12.1, -2.6), (13.4, -4.8), (14.8, -7.9)],
    "video6_196": [(9.7, -2.6), (12.3, -5.2), (15.1, -8.5), (18.6, -12.0)],
    "video6_539": [(10.2, 2.7), (13.2, 2.3), (16.1, 0.6), (18.9, -4.8), (19.3, -10.8)],
    "video6_588": [(10.7, -0.2), (15.1, 2.4), (18.7, 6.9), (20.9, 12.6)],
    "video5_256": [(10.4, 0.9), (13.9, 1.0), (17.8, 1.1), (21.9, 1.1)],
    "video8_124": [(10.0, 6.1), (13.5, 6.8), (18.6, 4.4), (20.9, -2.0), (22.2, -8.8)],
    "video8_496": [(12.3, 9.5), (15.6, 10.1), (22.4, 8.2)],
    # Our own track and car, 27.12. Photos of the laptop screen, flattened, so the old wrong yellow
    # line is in them. The pencil sketch next to the dashes used to be followed instead.
    "pencil_1": [(10.0, 4.0), (13.0, 8.0), (17.0, 12.0)],
    "pencil_2": [(10.0, 4.0), (13.0, 8.0), (16.0, 12.0)],
}
ROUGH = {"video6_147", "pencil_1", "pencil_2"}    # found, but up to 2.2 cm off the dashes


def look(config, name):
    frame = cv2.imread(str(ROOT / "tests" / "golden" / f"{name}.jpg"))
    view = BirdsEyeView(config.camera, (frame.shape[1], frame.shape[0]))
    return RoadSegmenter(config.camera, 12.0).segment(view.warp(frame), view), frame


@pytest.mark.parametrize("name", GOLDEN)
def test_road_lies_on_the_dashes_of_our_lane(config, name):
    road, _ = look(config, name)
    assert road.found
    dashes = np.array(GOLDEN[name])
    gaps = np.linalg.norm(dashes[:, None] - road.center[None], axis=2).min(1)
    assert gaps.max() < (2.5 if name in ROUGH else 1.2)


def test_when_one_border_is_not_enough_it_does_not_guess_the_wrong_side(config):
    """Two dashes at the edge of the picture. Not found is fine, the wrong side is not."""
    road, frame = look(config, "video6_245")
    assert not road.found or road.center[:, 1].min() > 3
    lane = LaneDetector(config.camera, 12.0).detect(frame)
    assert lane.found and lane.path[:, 1].min() > 3
