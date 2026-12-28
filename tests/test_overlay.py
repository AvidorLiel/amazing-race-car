import csv

import cv2

from src.control.lane_driver import load_driver_config, with_speed
from src.planning.speed_profile import load_race_config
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
