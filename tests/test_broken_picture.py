"""A picture that lost a part on the way must not steer the car."""
import cv2
import numpy as np
import pytest

from src.car.broken_picture import PictureCheck, is_broken
from src.sim.simulator import Simulator
from tests.conftest import ROOT, damage, load_config, load_track

REAL = sorted((ROOT / "tests" / "golden").glob("*.jpg"))
WINDOW = ROOT / "tests" / "golden" / "pencil_1.jpg"  # in full size


def test_a_picture_from_our_car_that_lost_a_packet():
    assert is_broken(cv2.imread(str(ROOT / "tests" / "golden" / "broken_wifi.png")))


@pytest.mark.parametrize("path", REAL, ids=lambda path: path.stem)
def test_real_pictures_are_whole(path):
    picture = cv2.imread(str(path))
    assert not is_broken(picture)
    assert is_broken(damage(picture))


@pytest.mark.parametrize("track", ["pink_1", "pink_2", "white_1"])
def test_simulated_pictures_are_whole(track):
    sim = Simulator(load_config(ROOT / "configs" / "sim.yaml"),
                    load_track(ROOT / "tracks" / f"{track}.yaml"))
    for _ in range(5):
        picture = sim.read()[1]
        assert not is_broken(picture)
    assert is_broken(damage(picture))


def test_a_blurred_picture_is_not_broken():
    """Fast driving smears the whole picture evenly. The road can still be seen in it."""
    picture = cv2.imread(str(REAL[0]))
    assert not is_broken(cv2.blur(picture, (25, 3)))


@pytest.mark.parametrize("path", REAL, ids=lambda path: path.stem)
def test_one_row_repeated_to_the_bottom(path):
    """What the decoder draws when nothing came after that row: only stripes, no blocks."""
    picture = cv2.imread(str(path))
    row = len(picture) * 3 // 4
    picture[row:] = picture[row]
    assert is_broken(picture)


def test_an_empty_floor_or_wall_is_not_broken():
    """It does not change from row to row either, but there is nothing in it to repeat."""
    picture = np.full((720, 1280, 3), 170, np.uint8)
    assert not is_broken(picture)
    picture[:] = np.linspace(160, 180, 1280, dtype=np.uint8)[None, :, None]
    assert not is_broken(picture)


def test_after_a_broken_picture_only_the_second_good_one_is_believed():
    good = cv2.imread(str(WINDOW))
    check = PictureCheck()
    pictures = [good, good, damage(good), good, damage(good), good, good, good]
    assert [check.is_good(picture) for picture in pictures] == \
        [True, True, False, False, False, False, True, True]


def test_after_a_broken_picture_little_damage_is_not_believed():
    """The next pictures are built on the broken one: the borders of the blocks fade, the damage stays."""
    good = cv2.imread(str(WINDOW))
    faded = cv2.addWeighted(good, 0.9, damage(good), 0.1, 0)
    assert not is_broken(faded)
    check = PictureCheck()
    assert check.is_good(faded)
    assert not check.is_good(damage(good))
    assert not any(check.is_good(faded) for _ in range(5))
