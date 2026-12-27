"""Learning the track in the first lap, and driving on when the video is cut."""
from dataclasses import replace

import numpy as np
import pytest

from src.planning.lap_memory import LapMemory
from src.sim.simulator import Simulator
from src.web.drivers import HeldButtons, build_driver
from tools.race_benchmark import believed_config
from tools.sim_race import race


def seen_from(track, cm, length=20):
    """The middle of the road from 7 cm ahead, as seen by a car on it."""
    line = np.vstack([track.centerline] * 3)
    steps = np.linalg.norm(np.diff(line, axis=0), axis=1)
    along = np.concatenate([[0], np.cumsum(steps)])

    def at(s):
        return np.column_stack([np.interp(s, along, line[:, k]) for k in range(2)])

    here, nose = at([cm, cm + 1])
    ahead = (nose - here) / np.linalg.norm(nose - here)
    step = at(np.arange(cm + 7, cm + 7 + length)) - here
    return np.column_stack([step @ ahead, step @ [-ahead[1], ahead[0]]])


def learn(track, until_cm, guess=1.0, step=1.2):
    """guess: the car believes it drives this much farther than it really does."""
    memory = LapMemory()
    learned_at = None
    for cm in np.arange(0, until_cm, step):
        memory.see(seen_from(track, cm), 0.9)
        if memory.learned and learned_at is None:
            learned_at = cm
        memory.move(step * guess)
    return memory, cm, learned_at


@pytest.mark.parametrize("backwards", [False, True])
def test_the_lap_is_learned_soon_after_the_start_line(track, backwards):
    track = track.reversed() if backwards else track
    memory, _, learned_at = learn(track, 560)
    assert track.length_cm < learned_at < track.length_cm + 150
    assert memory.lap_cm == pytest.approx(track.length_cm, abs=4)


@pytest.mark.parametrize("guess", [1.0, 0.94, 1.06])
def test_the_road_beyond_the_picture_is_right(track, guess):
    """Also when the measured speed is a little wrong."""
    memory, cm, _ = learn(track, 560, guess)
    seen, truth = seen_from(track, cm), seen_from(track, cm, 60)
    learned = memory.ahead(seen, 30)
    assert len(learned) >= 25
    gaps = np.linalg.norm(learned[:, None] - truth[None], axis=2).min(1)
    assert gaps[:20].max() < 4


def test_nothing_is_invented_in_the_first_lap(track):
    memory, cm, _ = learn(track, 250)
    assert not memory.learned
    assert len(memory.ahead(seen_from(track, cm), 30)) == 0


def test_a_straight_road_is_never_a_lap():
    memory = LapMemory()
    straight = np.column_stack([np.arange(7.0, 27), np.zeros(20)])
    for _ in range(600):
        memory.see(straight, 0.9)
        memory.move(1.0)
    assert not memory.learned


def test_another_road_makes_it_forget(track):
    memory, _, _ = learn(track, 560)
    turn = np.arange(20) / 12
    circle = np.column_stack([7 + 12 * np.sin(turn), 12 - 12 * np.cos(turn)])
    for _ in range(120):
        memory.see(circle, 0.9)
        memory.move(1.0)
    assert memory.lap_cm is None or memory.lap_cm < 200


# In the simulator

@pytest.mark.parametrize("top_speed", [35, 70])
def test_the_car_measures_its_own_speed(track, top_speed):
    """The settings say 47 cm/s. A guess that is far off sends the car out of the lane."""
    config = believed_config(20, 20)
    real = replace(config, car=replace(config.car, max_speed_cm_s=top_speed))
    sim, driver = Simulator(real, track), build_driver("race", config, 50, HeldButtons())
    exits = 0
    for _ in range(14 * 25):
        sim.send(*driver.decide(*sim.read()))
        exits += sim.ground_truth().lane_exit
    assert driver.speedometer.share == pytest.approx(top_speed / 47, rel=0.1)
    assert exits == 0


def test_short_cuts_in_the_video_do_not_end_the_race(track):
    result = race(believed_config(20, 20), track, 60, 36, cuts=0)
    assert result.laps > 2.4
    assert result.lane_exits == 0 and result.backed_up == 0


def test_without_pictures_the_car_slows_down_and_never_backs_up(track):
    config = believed_config(20, 20)
    sim, driver = Simulator(config, track), build_driver("race", config, 70, HeldButtons())
    for _ in range(50):
        sim.send(*driver.decide(*sim.read()))
    fast = sim.ground_truth().speed_cm_s
    speeds = [driver.coast(driver._motion.time_s + 0.04)[1] for _ in range(75)]
    assert fast > 15
    assert min(speeds) == 0                 # the known road ends
    assert max(speeds[10:]) <= 30


def test_without_pictures_the_car_stops_before_it_leaves_the_road(track):
    """27 December, in class: every third picture was broken, and the car drove off the board blind."""
    config = believed_config(20, 20)
    sim, driver = Simulator(config, track), build_driver("race", config, 40, HeldButtons())
    for _ in range(50):
        sim.send(*driver.decide(*sim.read()))
    speeds = [driver.coast(driver._motion.time_s + 0.04)[1] for _ in range(24)]
    assert speeds[4] > 0                    # a late picture is no reason to stop
    assert max(speeds[10:]) == 0            # 0.4 s


def test_after_such_a_stop_old_pictures_do_not_steer(track):
    """What waited on the way comes first, and it still shows the car driving."""
    config = believed_config(20, 20)
    sim, driver = Simulator(config, track), build_driver("race", config, 40, HeldButtons())
    for _ in range(50):
        sim.send(*driver.decide(*sim.read()))
    held_up = []
    for _ in range(12):
        held_up.append(sim.read()[1])
        sim.send(*driver.coast(driver._motion.time_s + 0.04))

    def speed_for(picture):
        command = driver.decide(driver._motion.time_s + 0.04, picture)
        sim.send(*command)
        return command[1]

    assert max(speed_for(picture) for picture in held_up) == 0
    speeds = [speed_for(sim.read()[1]) for _ in range(60)]
    assert speeds[0] == 0 and speeds[-1] > 0  # it stands, the pictures are new: drive on
