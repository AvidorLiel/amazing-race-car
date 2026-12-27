"""Pictures that come late, unevenly and broken, as in our recorded drives."""
from dataclasses import replace

import numpy as np
import pytest

from src.car.camera_stream import GAP_S
from src.sim.late_video import (BUSY_S, MOTOR_S, PICTURE_S, WAY_S, LateVideo, arrivals,
                                recorded_hold_ups)
from src.sim.simulator import Simulator
from src.sim.track import load_track
from tools.sim_race import our_car, race

# [measured] how far the wheels turned in our drives of 27.12, in degrees. In the afternoon half a turn of the
# wheel did as much as in a car with these angles. In the night the battery was full.
NIGHT = {"max_steer_left_deg": 11.6, "max_steer_right_deg": 16.2, "max_speed_cm_s": 85.0}
AFTERNOON = {"max_steer_left_deg": 19.0, "max_steer_right_deg": 22.0}


def test_held_up_pictures_come_together_and_the_oldest_first():
    taken = np.arange(1, 9) * 0.05
    comes = arrivals(taken, np.array([[WAY_S + 0.11, WAY_S + 0.31]]))
    assert comes[:2] == pytest.approx(taken[:2] + WAY_S)
    assert comes[2] == pytest.approx(WAY_S + 0.31)
    assert (np.diff(comes[2:6]) < 0.02).all()
    assert (np.diff(comes) > 0).all()
    assert comes[-1] == pytest.approx(taken[-1] + WAY_S)


def test_the_recorded_race_has_long_gaps():
    gaps = recorded_hold_ups(30, seed=1)
    assert len(gaps) > 20
    assert (gaps[:, 1] > gaps[:, 0]).all()
    assert not np.array_equal(gaps[:20], recorded_hold_ups(30, seed=2)[:20])


def test_after_a_gap_the_picture_is_not_an_old_one(small_config, track):
    """The car drives straight at a steady speed, so its place tells when the picture was taken."""
    config = replace(small_config, car=replace(small_config.car, command_latency_s=MOTOR_S))
    sim = Simulator(config, track)
    places, look = [], sim.look
    sim.look = lambda pose: places.append(pose.position()) or look(pose)
    video, times, late = LateVideo(sim, 1.5, np.array([[0.9, 1.07]])), [], 0
    while (news := video.read()) is not None:
        if news[1] is None:
            late += 1
        else:
            times.append(news[0])
        video.send(50, 40)
    after = int(np.flatnonzero(np.diff(times) > GAP_S)[0]) + 1
    moved_cm = np.linalg.norm(places[after] - places[after - 1])
    taken_later_s = moved_cm / sim.ground_truth().speed_cm_s
    assert late >= 1
    assert times[after] - times[after - 1] - taken_later_s < 1.5 * PICTURE_S


def test_a_punctual_video_has_the_measured_delay():
    """From the picture that shows something to the wheels, and back to the first picture that shows it."""
    assert WAY_S + BUSY_S + MOTOR_S == pytest.approx(0.21, abs=0.03)


@pytest.mark.parametrize("full_speed", [70, 95])
def test_late_pictures_and_a_full_battery_do_not_push_our_car_off_the_road(config, full_speed):
    """This is what went wrong on the pink board: it drove 27 or 38 cm/s with the same command."""
    result = race(our_car(config), load_track("tracks/pink_2.yaml"), 40, 14, late=3,
                  full_speed_cm_s=full_speed)
    assert (result.lane_exits, result.backed_up) == (0, 0)
    assert result.laps > 1.1


def test_broken_pictures_do_not_push_our_car_off_the_road(config, monkeypatch):
    """27 December: the pictures broke up right after the start, and the car drove off the board."""
    ours = our_car(config)
    ours = replace(ours, car=replace(ours.car, **NIGHT))

    def drive():
        return race(ours, load_track("tracks/pink_2.yaml"), 40, 10, late=2, broken=2)

    good = drive()
    assert (good.lane_exits, good.backed_up) == (0, 0)
    assert good.laps > 1
    monkeypatch.setattr("tools.sim_race.is_broken", lambda frame: False)
    assert drive().lane_exits > 0


@pytest.mark.parametrize("late", [1, 2])
def test_the_car_of_the_afternoon_does_not_zigzag(config, late):
    """It swung from side to side 1.1 to 1.4 times a second, also on the straight, because the settings
    said that the wheels turn less than they really do. Every correction was too strong."""
    seconds = 13
    result = race(our_car(config), load_track("tracks/white_1.yaml"), 40, seconds, late=late,
                  full_speed_cm_s=85, really=AFTERNOON)
    assert (result.lane_exits, result.backed_up) == (0, 0)
    assert result.swings / seconds < 0.5
