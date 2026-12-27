from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

import src.core.config
from src.core.config import load_config
from src.sim.late_video import lose_parts
from src.sim.track import load_track

ROOT = Path(__file__).resolve().parents[1]
src.core.config.MY_CAR = "my_car_of_the_tests.yaml"      # not the one that was measured on this computer


def damage(frame, seed=1):
    return lose_parts(frame, frame, np.random.default_rng(seed))


@pytest.fixture(scope="session")
def config():
    return load_config(ROOT / "configs" / "sim.yaml")


@pytest.fixture(scope="session")
def other_camera(config):
    """The camera angle we guessed before we measured our own. The places in the pictures of the
    course, which are from other cars, were written down with it."""
    return replace(config.camera, fx_px=557, fy_px=557, height_cm=3.1, pitch_down_deg=-1.5)


@pytest.fixture(scope="session")
def small_config(config):
    """Quarter resolution, no noise: fast and exact."""
    camera = replace(config.camera, width_px=320, height_px=180, fx_px=158, fy_px=158,
                     cx_px=160, cy_px=90)
    return replace(config, camera=camera, image=replace(config.image, noise_std=0, blur_px=0))


@pytest.fixture(scope="session")
def agile_config(small_config):
    """A car that turns tightly enough (about 16 cm circle) for the U-turns.

    The circle in configs/sim.yaml is too wide for them, see docs/simulator.md.
    """
    car = replace(small_config.car, max_steer_left_deg=27, max_steer_right_deg=27)
    return replace(small_config, car=car)


@pytest.fixture(scope="session")
def track():
    return load_track(ROOT / "tracks" / "pink_1.yaml")


@pytest.fixture(scope="session")
def white_track():
    """Our white board. Its road is 12 cm wide on the straights and up to 20 cm in the bends."""
    return load_track(ROOT / "tracks" / "white_1.yaml")
