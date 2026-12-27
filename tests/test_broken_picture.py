"""A picture that lost a part on the way must not steer the car."""
import cv2
import pytest

from src.car.broken_picture import is_broken
from src.sim.simulator import Simulator
from tests.conftest import ROOT, damage, load_config, load_track

REAL = sorted((ROOT / "tests" / "golden").glob("*.jpg"))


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
