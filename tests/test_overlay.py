import csv

import cv2
import numpy as np

from src.control.lane_driver import load_driver_config, with_speed
from src.perception.from_above import draw_from_above
from src.sim.simulator import Simulator
from src.planning.speed_profile import load_race_config
from src.web.drivers import HeldButtons, build_driver
from tests.conftest import ROOT
from tools.overlay import HOLD_FRAMES, PictureDriver, overlay


def test_every_picture_of_a_video_gets_a_center_line_and_commands(config, tmp_path):
    frame = cv2.imread(str(ROOT / "tests" / "golden" / "video5_256.jpg"))
    source = tmp_path / "car.mp4"
    writer = cv2.VideoWriter(str(source), cv2.VideoWriter_fourcc(*"mp4v"), 25, (848, 478))
    for _ in range(3):
        writer.write(frame)
    for _ in range(HOLD_FRAMES + 2):                  # nothing to see
        writer.write(frame * 0)
    writer.release()
    settings = with_speed(load_driver_config(ROOT / "configs" / "driver.yaml"), 80, config.car)
    driver = PictureDriver(settings, config.car, config.camera,
                           load_race_config(ROOT / "configs" / "race.yaml"))
    result = overlay(str(source), tmp_path / "out", driver)
    assert (result.frames, result.road) == (10, 3)
    rows = list(csv.DictReader(open(tmp_path / "out" / "commands.csv")))
    assert len(rows) == 10
    assert float(rows[2]["speed"]) > 0
    assert (rows[-1]["wheel"], rows[-1]["speed"]) == ("50", "0")   # no road: stop


def the_map(config, track, wheel=50.0):
    """The picture of a car that stands on a straight, before and after the small map is drawn on it."""
    driver = build_driver("race", config, 40, HeldButtons())
    time_s, frame = Simulator(config, track).read()
    driver.decide(time_s, frame)
    image = frame.copy()
    draw_from_above(image, frame, driver, wheel)
    return frame, image


def test_the_small_map_does_not_cover_the_road(config, track):
    frame, image = the_map(config, track)
    rows, columns = np.nonzero((frame != image).any(axis=2))
    assert image.shape == frame.shape
    assert rows.max() < 0.47 * frame.shape[0]
    assert columns.min() > 0.75 * frame.shape[1]


def test_from_above_a_straight_road_is_as_wide_far_away_as_near(config, track):
    """In the camera picture it gets narrower. That is why the driver works on the view from above."""
    _, image = the_map(config, track)
    corner = image[:round(0.46 * image.shape[0]), round(0.75 * image.shape[1]):].astype(int)
    red = (corner[..., 2] > 180) & (corner[..., 1] < 90) & (corner[..., 0] < 90)
    wide = [np.ptp(np.flatnonzero(row)) for row in red if row.any()]
    far, near = np.median(wide[:15]), np.median(wide[-15:])
    assert len(wide) > 60
    assert near > 20
    assert abs(near - far) < 0.1 * near


def test_the_small_map_shows_how_the_wheels_are_turned(config, track):
    _, straight = the_map(config, track)
    _, turned = the_map(config, track, wheel=100.0)
    assert (straight != turned).any()
