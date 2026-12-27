import math
from dataclasses import replace

import numpy as np
import pytest
import yaml

from src.car.link import load_link_config
from src.core.config import MY_CAR, as_real_car, load_config, settings_files
from tests.conftest import ROOT
from tools import calibrate
from tools.calibrate import Drive, Measured, measure, new_settings
from tools.sim_race import race

GOOD = Measured(top_cm_s=66.0, left_deg=-17.0, straight_deg=3.0, right_deg=21.0, delay_s=0.2,
                windows=400, error_deg=5.0)


@pytest.fixture
def configs(tmp_path):
    """A copy of our settings, to write beside them."""
    for name in ("sim.yaml", "real.yaml"):
        (tmp_path / name).write_text((ROOT / "configs" / name).read_text("utf-8"), "utf-8")
    return tmp_path


def test_the_values_of_this_car_win_over_the_common_ones(configs):
    before = load_link_config(configs / "real.yaml")
    (configs / MY_CAR).write_text("link: {steer_center_byte: 121}\ncar: {max_speed_cm_s: 71.5}\n")
    link = load_link_config(configs / "real.yaml")
    sim = as_real_car(load_config(configs / "sim.yaml"), configs / "real.yaml")
    assert link == replace(before, steer_center_byte=121)
    assert sim.car.max_speed_cm_s == 71.5
    assert sim.car.max_steer_left_deg == \
        as_real_car(sim, ROOT / "configs" / "real.yaml").car.max_steer_left_deg


def test_a_recording_keeps_the_values_of_this_car_too(configs):
    common = [str(configs / "sim.yaml"), str(configs / "real.yaml")]
    assert settings_files(common) == common
    (configs / MY_CAR).write_text("car: {max_speed_cm_s: 71.5}\n")
    assert settings_files(common) == [*common, str(configs / MY_CAR)]


def test_a_known_car_is_measured_from_its_recording(config, white_track, tmp_path):
    """The driver believes the settings. The car is another one: faster, turns less to the left and more
    to the right, and pulls to the right."""
    ours = as_real_car(config, ROOT / "configs" / "real.yaml")
    small = replace(ours.camera, width_px=640, height_px=360, fx_px=ours.camera.fx_px / 2,
                    fy_px=ours.camera.fy_px / 2, cx_px=320, cy_px=180)
    ours = replace(ours, camera=small)
    really = {"max_steer_left_deg": 15.0, "max_steer_right_deg": 23.0, "steer_trim_deg": 2.0}
    race(ours, white_track, 40, 20, tmp_path / "run", full_speed_cm_s=75, really=really)
    seen = measure(calibrate.watch(tmp_path / "run", ours.camera, 12.0), ours.car)
    assert seen.top_cm_s == pytest.approx(75, abs=4)
    assert seen.left_deg == pytest.approx(-13, abs=2)
    assert seen.straight_deg == pytest.approx(2, abs=1)
    assert seen.right_deg == pytest.approx(25, abs=2.5)


def test_too_little_driving_says_nothing(config):
    still = Drive(np.arange(50) / 25, np.full(50, 50.0), np.zeros(50), np.zeros(50), np.zeros(50),
                  np.arange(-1, 49) / 25)
    assert measure(still, config.car) is None


def test_the_new_settings_make_50_percent_straight():
    link = replace(load_link_config(ROOT / "configs/real.yaml"), steer_left_byte=32,
                   steer_center_byte=128, steer_right_byte=224)
    link_changes, car_changes = new_settings(GOOD, link)
    center = link_changes["steer_center_byte"]
    # Between the byte 32, which turns 17 degrees to the left, and 128, which turns 3 to the right
    assert -17 + 20 * (center - 32) / 96 == pytest.approx(0, abs=0.15)
    assert car_changes == {"max_speed_cm_s": 66.0, "max_steer_left_deg": 17.0, "max_steer_right_deg": 21.0}


def test_a_car_that_pulls_to_the_left_gets_a_higher_byte():
    link = replace(load_link_config(ROOT / "configs/real.yaml"), steer_left_byte=32,
                   steer_center_byte=128, steer_right_byte=224)
    center = new_settings(replace(GOOD, straight_deg=-3.0), link)[0]["steer_center_byte"]
    assert -3 + 24 * (center - 128) / 96 == pytest.approx(0, abs=0.15)


@pytest.mark.parametrize("wrong", [{"top_cm_s": 8.0}, {"left_deg": -3.0}, {"right_deg": 44.0},
                                   {"straight_deg": 11.0}])
def test_an_answer_that_no_car_of_ours_can_have_is_refused(wrong):
    assert calibrate.problem(GOOD) is None
    assert calibrate.problem(replace(GOOD, **wrong))


def test_it_is_saved_only_if_the_person_agrees(configs):
    link = load_link_config(configs / "real.yaml")
    changes = new_settings(GOOD, link)
    assert not calibrate.save(changes, configs, "a drive", lambda _: "n")
    assert not (configs / MY_CAR).exists()
    assert calibrate.save(changes, configs, "a drive", lambda _: "")
    assert yaml.safe_load((configs / MY_CAR).read_text("utf-8")) == {"link": changes[0], "car": changes[1]}
    assert load_link_config(configs / "real.yaml").steer_center_byte == changes[0]["steer_center_byte"]
    assert math.isclose(as_real_car(load_config(configs / "sim.yaml"), configs / "real.yaml").car.max_speed_cm_s, 66)
