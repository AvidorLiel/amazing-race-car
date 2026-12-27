"""The camera's own clock tells how late a picture came."""
import numpy as np
import pytest

from src.car.lateness import ENOUGH_S, Lateness

STEP_S = 0.047


def answers(way_s, taken=lambda k: 1000 + k * STEP_S):
    """way_s: how long each picture was on its way. taken: what the camera's clock says."""
    lateness = Lateness()
    return [lateness.of(50 + k * STEP_S + way, taken(k)) for k, way in enumerate(way_s)]


def test_a_picture_that_waited_on_the_way():
    way_s = np.full(300, 0.1)
    way_s[250:260] = 0.25
    late_s = answers(way_s)
    assert late_s[249] == pytest.approx(0, abs=0.001) and late_s[260] == pytest.approx(0, abs=0.001)
    assert late_s[250:260] == pytest.approx([0.15] * 10, abs=0.001)


def test_nothing_is_said_before_there_is_enough_to_compare():
    way_s = np.full(120, 0.1)
    way_s[5::10] = 0.3
    late_s = np.array(answers(way_s))
    enough = round(ENOUGH_S / STEP_S) + 6
    assert not late_s[:enough - 7].any()
    assert late_s[enough:].max() == pytest.approx(0.2, abs=0.001)


@pytest.mark.parametrize("taken", [lambda k: 0.0, lambda k: k * 0.040, lambda k: k * 0.050],
                         ids=["no clock", "it counts pictures, 25 a second", "20 a second"])
def test_a_camera_that_does_not_tell_the_time(taken):
    rng = np.random.default_rng(1)
    assert max(answers(0.1 + 0.05 * rng.random(600), taken)) < 0.12


def test_after_a_new_connection_the_clock_starts_again():
    late_s = answers(np.full(700, 0.1), lambda k: k * STEP_S if k < 300 else (k - 300) * STEP_S)
    assert late_s == pytest.approx([0] * 700, abs=0.001)
