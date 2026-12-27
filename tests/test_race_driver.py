import math
from dataclasses import replace

import numpy as np
import pytest

from src.control.lane_driver import load_driver_config, with_speed
from src.control.pure_pursuit import wheel_toward
from src.control.race_driver import RaceDriver, _add_what_follows, find_line
from src.core.road import Road, SpeedPlan
from src.core.types import Pose
from src.planning.speed_profile import load_race_config
from src.sim.camera import GroundCamera
from src.sim.car import CarModel
from src.sim.simulator import Simulator
from src.sim.track import random_variation
from tests.conftest import ROOT

FPS = 25


@pytest.fixture(scope="module")
def race():
    return load_race_config(ROOT / "configs" / "race.yaml")


@pytest.fixture(scope="module")
def world(config):
    """Half resolution and a 20 cm turning circle."""
    c = config.camera
    camera = replace(c, width_px=640, height_px=360, fx_px=c.fx_px / 2, fy_px=c.fy_px / 2,
                     cx_px=c.cx_px / 2, cy_px=c.cy_px / 2)
    return replace(config, camera=camera, car=circle(config.car, 20))


def circle(car, right_cm, left_cm=None):
    left_cm = left_cm or right_cm
    return replace(car, max_steer_right_deg=math.degrees(math.atan(8 / right_cm)),
                   max_steer_left_deg=math.degrees(math.atan(8 / left_cm)))


def settings(car, speed_pct=60):
    return with_speed(load_driver_config(ROOT / "configs" / "driver.yaml"), speed_pct, car)


class FakeSegmenter:
    """Always sees the same road."""

    def __init__(self, center, confidence=1.0):
        self.half_lane_cm = 6.0
        self.dashes, self.ink = (), np.zeros((310, 480), np.uint8)
        self.floor = np.ones((310, 480), bool)
        self.answer = Road(np.ones((310, 480), bool), np.asarray(center, float),
                           confidence=confidence)

    def segment(self, flat, view, known=None, inside=False):
        return self.answer


def racer(world, race, segmenter=None, speed_pct=60):
    driver = RaceDriver(settings(world.car, speed_pct), world.car, world.camera, race)
    if segmenter:
        driver.segmenter = segmenter
    return driver


def picture(world, track, index=10):
    x, y = track.centerline[index]
    pose = Pose(float(x), float(y), float(track.headings[index]))
    return GroundCamera(world.camera).render(track.render(20), 20, pose)


def straight(length_cm):
    return np.column_stack([np.arange(0, length_cm + 1.0), np.zeros(length_cm + 1)])


def u_turn(before_cm, radius_cm, side=1):
    turn = np.radians(np.arange(5, 181, 5))
    arc = np.column_stack([before_cm + radius_cm * np.sin(turn),
                           side * radius_cm * (1 - np.cos(turn))])
    back = np.column_stack([np.arange(before_cm - 1, before_cm - 20, -1.0),
                            np.full(19, side * 2.0 * radius_cm)])
    return np.vstack([straight(int(before_cm)), arc, back])


def worst_corner(line, road, car):
    """Largest distance of a car corner from the middle of the road, driving along the line."""
    ahead = np.gradient(line, axis=0)
    ahead /= np.linalg.norm(ahead, axis=1, keepdims=True)
    side = np.column_stack([-ahead[:, 1], ahead[:, 0]])
    overhang = (car.length_cm - car.wheelbase_cm) / 2
    corners = [line + ahead * a + side * s * car.width_cm / 2
               for a in (car.wheelbase_cm + overhang, -overhang) for s in (-1, 1)]
    fine = np.vstack([np.linspace(a, b, 10) for a, b in zip(road[:-1], road[1:])])
    gaps = [np.linalg.norm(c[:, None] - fine[None], axis=2).min(1) for c in corners]
    return float(np.max(gaps))


def test_line_on_a_straight_road_goes_straight(world, race):
    line = find_line(straight(35), 0.0, world.car, 6.0, race)
    assert np.abs(line[:, 1]).max() < 0.3
    assert line[-1, 0] > 25


def test_line_returns_to_the_middle_of_a_straight_road(world, race):
    line = find_line(straight(35) + [0, 2.0], 0.0, world.car, 6.0, race)
    assert line[0] == pytest.approx([0, 0])
    assert line[-1, 1] > 1.0


@pytest.mark.parametrize("side", [-1, 1])
def test_line_swings_wide_to_pass_a_u_turn_tighter_than_the_car_turns(world, race, side):
    car = circle(world.car, 26)
    road = u_turn(16, 9.0, side)
    line = find_line(road, 0.0, car, 6.0, race)
    before = line[line[:, 0] < 16]
    assert (before[:, 1] * side).min() < -1.0          # to the outside first
    assert worst_corner(line, road, car) < 6.0


def test_line_knows_that_the_car_turns_wider_to_the_left(world, race):
    car = circle(world.car, 20, 40)
    right, left = (find_line(u_turn(12, 9.0, side), 0.0, car, 6.0, race) for side in (1, -1))
    turned_right, turned_left = (np.interp(10, line[:8, 0], np.abs(line[:8, 1]))
                                 for line in (right, left))
    assert turned_left > turned_right + 0.3            # so it must start turning earlier


def correction(world, race, right_cm, nose_right_deg):
    """How much of the wheel a mistake gets on a straight road: 0 is straight on, 1 is full lock."""
    nose, ahead = math.radians(nose_right_deg), np.arange(-8, 34, 0.5)
    road = np.column_stack([ahead * math.cos(nose), -ahead * math.sin(nose) - right_cm])
    line = find_line(road, 0.0, world.car, 6.0, race)
    along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    goal = [np.interp(race.lookahead_cm, along, line[:, k]) for k in (0, 1)]
    wheel = wheel_toward(*goal, world.car.wheelbase_cm, world.car.max_steer_left_deg,
                         world.car.max_steer_right_deg)
    return abs(wheel - 50) / 50


def test_a_small_mistake_gets_a_small_correction(world, race):
    """The wheels answer a quarter of a second late. A strong correction has turned the car too far by
    then, so it needs one to the other side, and the car swings until it leaves the road."""
    assert correction(world, race, 1, 0) < 0.2
    assert correction(world, race, 0, 10) < 0.45
    assert correction(world, race, 2, 10) < 0.6


def test_near_the_border_the_correction_is_strong(world, race):
    assert correction(world, race, 3, 15) > 0.7


def test_no_road_gives_no_line(world, race):
    assert find_line(np.empty((0, 2)), 0.0, world.car, 6.0, race) is None


def test_empty_floor_stops_the_car(world, race):
    driver = racer(world, race)
    assert driver.decide(0.04, np.full((360, 640, 3), 130, np.uint8)) == (50.0, 0.0)
    assert driver.mode == driver.behavior == driver.plan.action == "stop"
    assert isinstance(driver.road, Road) and not driver.road.found


def right_bend():
    return np.column_stack([np.arange(5, 30.0), np.arange(0, 25.0) ** 2 / 60])


def test_the_road_between_the_borders_comes_before_the_dashes(world, race, track):
    driver = racer(world, race, FakeSegmenter(right_bend()))
    wheel, _ = driver.decide(0.04, picture(world, track))  # the dashes go straight on
    assert driver.mode == "road" and wheel > 52
    assert isinstance(driver.plan, SpeedPlan) and driver.plan.action == "accelerate"
    assert len(driver.plan.path) == len(driver.plan.speed_cm_s)
    assert driver.obstacles == [] and driver.nearest_obstacle is None


def test_dashes_are_followed_when_the_road_is_doubtful(world, race, track):
    driver = racer(world, race, FakeSegmenter(right_bend(), confidence=0.05))
    wheel, speed = driver.decide(0.04, picture(world, track))
    assert driver.mode == "chain"
    assert abs(wheel - 50) < 10 and speed > 0


def test_the_lane_next_to_ours_is_not_followed(world, race, track):
    driver = racer(world, race, FakeSegmenter(straight(30)))
    frame = picture(world, track)
    driver.decide(0.04, frame)
    driver.segmenter = FakeSegmenter(straight(30) + [0, 12], confidence=0.66)
    wheel, _ = driver.decide(0.08, frame)
    assert driver.mode != "road"
    assert abs(wheel - 50) < 15


def test_a_road_that_crosses_into_the_next_lane_is_cut_there(world, race, track):
    driver = racer(world, race, FakeSegmenter(straight(30)))
    frame = picture(world, track)
    driver.decide(0.04, frame)
    crossing = straight(30)
    crossing[15:, 1] = np.minimum(12, 2.0 * np.arange(len(crossing) - 15))
    driver.segmenter = FakeSegmenter(crossing)
    driver.decide(0.08, frame)
    assert driver.mode == "road"
    assert np.abs(driver.estimate.path[:, 1]).max() <= 4


def test_one_bad_start_does_not_wipe_out_the_road_beside_the_car(world, race, track):
    driver = racer(world, race, FakeSegmenter(straight(30)))
    frame = picture(world, track)
    driver.decide(0.04, frame)
    bent = straight(30)[9:]
    bent[:2, 1] = 2.5, 1.0                                  # it starts in the wrong place
    driver.segmenter = FakeSegmenter(bent)
    driver.decide(0.08, frame)
    assert np.linalg.norm(driver._path, axis=1).min() < 1   # still knows the road beside it
    assert np.abs(driver._path[:, 1]).max() < 1.5


def test_a_start_that_stays_different_is_believed(world, race, track):
    driver = racer(world, race, FakeSegmenter(straight(30)))
    frame = picture(world, track)
    driver.decide(0.04, frame)
    bent = straight(30)[9:]
    bent[:2, 1] = 2.5, 1.0
    driver.segmenter = FakeSegmenter(bent)
    for k in range(2, 6):
        driver.decide(k / FPS, frame)
    assert np.abs(driver._path[:, 1]).max() > 2


def test_a_crooked_end_of_the_road_does_not_stay_in_memory(world, race, track):
    """The road ends at the edge of the picture and is less exact there. The same place was seen
    better before. The crooked end stayed in memory, and in a U-turn the car drove by it."""
    driver = racer(world, race, FakeSegmenter(straight(30)))
    frame = picture(world, track)
    driver.decide(0.04, frame)
    crooked = straight(18)
    crooked[-3:, 1] = 0.6, 1.4, 2.4
    driver.segmenter = FakeSegmenter(crooked)
    for k in range(2, 5):
        driver.decide(k / FPS, frame)
    assert driver._path[:, 0].max() > 28
    assert np.abs(driver._path[:, 1]).max() < 0.7


def test_an_old_road_that_goes_elsewhere_is_not_added(world, race, track):
    seen, old = straight(18), np.column_stack([np.full(20, 18.5), np.arange(0, 20.0)])
    assert len(_add_what_follows(seen, old)) == len(seen)
    assert len(_add_what_follows(seen, straight(30))) > len(seen) + 8


def test_a_wrong_memory_is_given_up_after_a_few_pictures(world, race, track):
    driver = racer(world, race, FakeSegmenter(straight(30) + [0, 8]))
    frame = picture(world, track)
    driver.decide(0.04, frame)
    driver.segmenter = FakeSegmenter(straight(30))
    for k in range(2, 6):
        driver.decide(k / FPS, frame)
    assert driver.mode == "road"


def test_dashes_that_disagree_with_the_road_seen_before_are_ignored(world, race, track):
    driver = racer(world, race, FakeSegmenter(right_bend() + [0, 5]))
    frame = picture(world, track)
    driver.decide(0.04, frame)
    driver.segmenter = FakeSegmenter(right_bend(), confidence=0.0)
    driver.decide(0.08, frame)
    assert driver.mode != "chain"


def test_without_road_or_dashes_a_solid_line_is_followed(world, race, track):
    bare = replace(track, dash_length_cm=(0.01, 0.01), dash_gap_cm=(400, 400))
    driver = racer(world, race, FakeSegmenter(straight(25), confidence=0.0))
    driver.decide(0.04, picture(world, bare))
    assert driver.mode == "wall"


def test_measured_speeds_are_used_to_guess_the_motion(world, race, track):
    race = replace(race, measured_speeds=[[25, 10], [100, 83]], trusted_ahead_cm=80)
    driver = racer(world, race, FakeSegmenter(straight(48)), speed_pct=100)
    for k in range(1, 50):
        driver.decide(k / FPS, picture(world, track))
    assert driver._motion.speed_cm_s > world.car.max_speed_cm_s


def test_memory_bridges_a_short_gap_then_the_car_stops(world, race, track):
    driver = racer(world, race)
    driver.decide(0.04, picture(world, track))
    blank = np.full((360, 640, 3), 130, np.uint8)
    assert driver.decide(0.08, blank)[1] > 0
    assert driver.mode == "memory"
    for k in range(3, 40):
        _, speed = driver.decide(k / FPS, blank)
    assert speed == 0


def test_the_first_picture_is_quick_also_when_the_computer_was_on_for_a_day(world, race, track,
                                                                           monkeypatch):
    """The clock of the computer does not start at zero. Small steps from there would freeze the driver."""
    steps, step = [], CarModel.step
    monkeypatch.setattr(CarModel, "step", lambda self, dt: steps.append(dt) or step(self, dt))
    frame, driver = picture(world, track), racer(world, race)
    steps.clear()
    driver.decide(24 * 3600.0, frame)
    assert driver._motion.time_s == pytest.approx(24 * 3600.0)
    assert len(steps) < 1000


def test_the_car_knows_where_it_is_also_when_a_picture_is_late(world, race):
    """A command acts only after the delay. In a gap of 0.3 s it must not count from the start."""
    driver, car = racer(world, race), CarModel(world.car, Pose(0, 0, 0))
    for model in (driver._motion, car):
        for _ in range(20):
            model.command(50, 40)
            model.step(0.05)
        model.command(100, 40)
    driver._move_to(1.3)
    while car.time_s < 1.3:
        car.step(0.002)
    assert np.linalg.norm(driver._motion.pose.position() - car.pose.position()) < 0.3
    assert abs(math.degrees(driver._motion.pose.heading - car.pose.heading)) < 1.5


def test_speed_limit_is_obeyed(world, race, track):
    frame = picture(world, track)
    for limit in (0, 30, 60):
        driver = racer(world, race, speed_pct=limit)
        speeds = [driver.decide(k / FPS, frame)[1] for k in range(1, 6)]
        assert max(speeds) <= limit
        assert limit == 0 or min(speeds) >= min(limit, race.min_drive_pct)


def test_turn_early_turns_the_wheel_sooner(world, race):
    """The road goes straight and then bends: with more time to aim ahead it turns earlier."""
    def first_turn_cm(turn_early_s):
        settings = replace(race, turn_early_s=turn_early_s)
        for ahead in np.arange(30, 0, -1.0):
            driver = racer(world, settings, FakeSegmenter(u_turn(ahead, 10.0)))
            driver._motion.speed_cm_s = 30.0
            driver._motion.command(50, 64)
            wheel, _ = driver.decide(0.04, np.full((360, 640, 3), 130, np.uint8))
            if wheel > 60:
                return ahead
    distances = [first_turn_cm(early) for early in (0.0, 0.1, 0.2)]
    assert distances[0] < distances[1] < distances[2]


def lap(world, race, track, speed_pct, truth=None, seconds=30):
    sim = Simulator(replace(world, car=truth or world.car), track)
    driver = racer(world, race, speed_pct=speed_pct)
    time_s, frame = sim.read()
    while sim.ground_truth().progress_cm < 1.05 * track.length_cm:
        sim.send(*driver.decide(time_s, frame))
        time_s, frame = sim.read()
        assert not sim.ground_truth().lane_exit, f"left the lane at {time_s:.2f} s"
        assert time_s < seconds
    return time_s


@pytest.mark.parametrize("sheet", ["forward", "reversed", "bad dashes", "variation"])
def test_fast_lap_stays_in_the_lane(world, race, track, sheet):
    track = {"forward": track, "reversed": track.reversed(),
             "bad dashes": replace(track, dash_length_cm=(0.5, 7), dash_gap_cm=(1, 15)),
             "variation": random_variation(track, 7)}[sheet]
    assert lap(world, race, track, 80) < 14


def test_a_car_that_reacts_late_stays_in_the_lane(world, race, track):
    """At 60% it touches the line for a moment, since the simulated camera has the measured angle:
    it sees the floor only from 10 cm ahead of the rear wheels, and we had guessed 8.5 cm."""
    truth = replace(world.car, command_latency_s=0.18)
    lap(world, race, track, 50, truth)
