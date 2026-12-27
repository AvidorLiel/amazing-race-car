"""Marker or pencil? Checked on drawn pictures and on photos of our own track."""
from dataclasses import replace

import cv2
import numpy as np
import pytest

from src.control.lane_driver import load_driver_config
from src.perception.bev import BirdsEyeView
from src.perception.ink import find_ink
from src.sim.simulator import Simulator
from src.web.drivers import HeldButtons, build_driver
from tests.conftest import ROOT

SHEET, MARKER, PENCIL = 190, 12, 95            # gray levels as on our track: the pencil is 0.5 dark
SHAPE = (310, 480)                             # 38 cm ahead at the top, 7 cm at the bottom, 1 mm a pixel
EVERYWHERE = np.ones(SHAPE, bool)


@pytest.fixture
def picture():
    return np.full((*SHAPE, 3), SHEET, np.uint8)


def draw(picture, start, end, gray, width):
    cv2.line(picture, start, end, (gray,) * 3, width)


def test_marker_is_ink_and_pencil_is_not(picture):
    draw(picture, (100, 300), (100, 60), MARKER, 4)
    draw(picture, (200, 300), (260, 60), PENCIL, 1)
    draw(picture, (150, 200), (400, 230), PENCIL, 1)       # and strokes that cross
    ink = find_ink(picture, EVERYWHERE)
    assert ink[70:290, 98:103].any(1).all()
    assert not ink[:, 110:].any()


def test_pencil_does_not_join_the_dashes_it_touches(picture):
    draw(picture, (240, 305), (240, 20), PENCIL, 1)
    starts = range(280, 60, -50)
    for start in starts:
        draw(picture, (240, start), (240, start - 22), MARKER, 5)
    count, _ = cv2.connectedComponents(find_ink(picture, EVERYWHERE))
    assert count - 1 == len(starts)


def test_a_marker_line_keeps_its_soft_edges(picture):
    draw(picture, (100, 300), (100, 200), MARKER, 4)
    ink = find_ink(cv2.GaussianBlur(picture, (5, 5), 1.0), EVERYWHERE)
    assert 4 <= ink[250].sum() <= 8


def test_a_blurred_line_far_away_is_still_a_line(picture):
    """There it is thinner than a camera pixel, so even black marker looks gray."""
    draw(picture, (60, 80), (420, 80), MARKER, 4)
    blurred = cv2.GaussianBlur(picture, (1, 15), 0, sigmaY=4)
    assert blurred[80, 200, 0] > 90                         # as light as the pencil
    assert find_ink(blurred, EVERYWHERE)[80, 70:410].all()


@pytest.mark.parametrize("light", [0.4, 0.7, 1.3])
def test_the_light_in_the_room_does_not_matter(picture, light):
    draw(picture, (100, 300), (160, 60), MARKER, 4)
    draw(picture, (300, 300), (340, 60), PENCIL, 1)
    other = (picture * light).clip(0, 255).astype(np.uint8)
    same = find_ink(picture, EVERYWHERE) == find_ink(other, EVERYWHERE)
    assert same.mean() > 0.998


def test_the_board_between_two_bright_reflections_is_not_a_line(picture):
    picture[:] = 130
    for column in (150, 170, 190):
        draw(picture, (column, 0), (column + 20, 200), 250, 9)
    picture = cv2.GaussianBlur(picture, (5, 5), 0)
    draw(picture, (300, 300), (340, 60), MARKER, 4)
    ink = find_ink(picture, EVERYWHERE)
    assert ink[70:290, 290:350].any(1).all()
    assert not ink[:, :250].any()


def test_a_higher_limit_is_less_sensitive(picture):
    draw(picture, (100, 300), (100, 200), MARKER, 2)
    assert find_ink(picture, EVERYWHERE, min_ink=0.2).any()
    assert not find_ink(picture, EVERYWHERE, min_ink=0.7).any()


@pytest.mark.parametrize("name", ["camera", "race"])
def test_the_limit_in_the_settings_is_used(small_config, track, monkeypatch, name):
    frame = Simulator(small_config, track).read()[1]
    assert build_driver(name, small_config, 40, HeldButtons()).decide(0.04, frame)[1] > 0
    settings = replace(load_driver_config(ROOT / "configs" / "driver.yaml"), min_ink=0.95)
    monkeypatch.setattr("src.web.drivers.load_driver_config", lambda _: settings)
    assert build_driver(name, small_config, 40, HeldButtons()).decide(0.04, frame)[1] == 0


def test_the_edge_of_the_picture_is_not_a_line(picture):
    """Outside the camera picture the view is filled with something, here brighter than the sheet."""
    visible = EVERYWHERE.copy()
    visible[:, 300:] = False
    picture[:, 300:] = 255
    assert not find_ink(picture, visible).any()
    picture[:, 300:] = 0
    assert not find_ink(picture, visible, light_lines=True).any()


# Camera pixels on the photos of our track: pencil lines, and marks of marker.
PENCIL_LINES = [[(1150, 712), (1180, 690), (1195, 678)],
                [(440, 715), (480, 695), (530, 668), (580, 643), (620, 620)]]
BORDER = [(200, 558), (400, 535), (600, 512), (800, 488), (1000, 462)]
DASHES = [(990, 668), (1090, 560), (1172, 509)]    # the next one is in the dark corner of the screen


@pytest.mark.parametrize("name", ["pencil_1", "pencil_2"])
def test_photos_of_our_own_track(config, name):
    frame = cv2.imread(str(ROOT / "tests" / "golden" / f"{name}.jpg"))
    view = BirdsEyeView(config.camera, (frame.shape[1], frame.shape[0]))
    count, marks = cv2.connectedComponents(find_ink(view.warp(frame), view.visible))
    rows, columns = np.nonzero(view.visible)
    in_frame = view.to_frame(view.to_floor(np.column_stack([columns, rows])))

    def marks_at(spots):
        """The number of the ink mark within 2 mm of each spot, 0 for none."""
        nearest = [int(np.linalg.norm(in_frame - spot, axis=1).argmin()) for spot in spots]
        return [int(marks[y - 2:y + 3, x - 2:x + 3].max())
                for y, x in zip(rows[nearest], columns[nearest])]

    pencil = [np.linspace(a, b, 15) for line in PENCIL_LINES for a, b in zip(line, line[1:])]
    assert not any(marks_at(np.vstack(pencil)))
    border, dashes = marks_at(BORDER), marks_at(DASHES)
    assert len(set(border)) == 1 and border[0] > 0           # one long line
    assert 0 not in dashes and len(set(dashes)) == len(dashes)  # the pencil does not join them
