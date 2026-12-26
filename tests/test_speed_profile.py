import math
from dataclasses import replace

import numpy as np
import pytest

from src.planning.speed_profile import command_for, load_race_config, plan_speed, speed_at
from tests.conftest import ROOT


@pytest.fixture(scope="module")
def race():
    return load_race_config(ROOT / "configs" / "race.yaml")


@pytest.fixture(scope="module")
def car(config):
    return replace(config.car, max_speed_cm_s=60.0)


def straight(length_cm, step_cm=2.0):
    forward = np.arange(0, length_cm + 0.01, step_cm)
    return np.column_stack([forward, np.zeros(len(forward))])


def bend(straight_cm, radius_cm, turn_deg, side=1):
    """A straight, then an arc to the right (side=1) or left (side=-1)."""
    turn = np.radians(np.arange(5, turn_deg + 1, 5))
    arc = np.column_stack([straight_cm + radius_cm * np.sin(turn),
                           side * radius_cm * (1 - np.cos(turn))])
    return np.vstack([straight(straight_cm), arc])


def test_no_road_means_stop(car, race):
    for path in (np.empty((0, 2)), np.array([[5.0, 0.0]]), np.zeros((4, 2))):
        plan = plan_speed(path, 20.0, car, race)
        assert (plan.action, plan.target_pct) == ("stop", 0.0)


def test_the_road_must_be_finite_numbers(car, race):
    path = straight(30)
    path[3] = math.nan
    assert plan_speed(path, 20.0, car, race).action == "stop"


def test_long_straight_from_standstill_accelerates(car, race):
    plan = plan_speed(straight(80), 0.0, car, race)
    assert plan.action == "accelerate"
    assert plan.target_pct > 40
    assert plan.speed_cm_s.max() > 30


def test_speed_never_exceeds_the_top_speed(car, race):
    plan = plan_speed(straight(200), 60.0, car, race)
    assert plan.speed_cm_s.max() <= 60.0
    assert plan.target_pct <= 100


def test_brakes_before_a_bend_and_not_in_it(car, race):
    plan = plan_speed(bend(18, 8, 170), 52.0, car, race)
    assert plan.action == "brake"
    enters = int(np.argmin(np.abs(plan.path[:, 0] - 18)))
    middle = enters + round(8 * math.pi / 3)
    assert plan.speed_cm_s[enters] < 40
    assert plan.speed_cm_s[enters] <= plan.speed_cm_s[middle] + 10


def test_tighter_bends_are_slower(car, race):
    slowest = [plan_speed(bend(20, r, 120), 30.0, car, race).speed_cm_s[20:30].min()
               for r in (8, 14, 30)]
    assert slowest == sorted(slowest)
    assert slowest[0] < slowest[2]


def test_left_and_right_bends_are_the_same(car, race):
    left, right = (plan_speed(bend(20, 9, 150, side), 30.0, car, race) for side in (-1, 1))
    assert left.speed_cm_s == pytest.approx(right.speed_cm_s)


def test_speed_changes_no_faster_than_the_car_can(car, race):
    plan = plan_speed(bend(30, 8, 170), 20.0, car, race)
    steps = np.linalg.norm(np.diff(plan.path, axis=0), axis=1)
    change = np.diff(plan.speed_cm_s ** 2) / (2 * steps)
    assert change.max() <= race.max_accel_cm_s2 * 1.01
    assert change.min() >= -race.max_brake_cm_s2 * 1.01


def test_can_stop_where_the_visible_road_ends(car, race):
    plan = plan_speed(straight(15), 33.0, car, race)
    assert plan.speed_cm_s[-1] == 0
    assert plan.action == "brake"
    # The speed one reaction later still leaves room for a full stop.
    reaction = car.command_latency_s + car.speed_time_constant_s
    ahead = 15 - plan.path[:, 0]
    slow_enough = plan.speed_cm_s <= ahead / reaction + 1e-6
    assert slow_enough[plan.path[:, 0] > 6].all()


def test_a_longer_view_allows_more_speed(car, race):
    speeds = [plan_speed(straight(n), 0.0, car, race).speed_cm_s.max() for n in (10, 20, 60)]
    assert speeds[0] < speeds[1] < speeds[2]


def test_arrival_times_grow_and_end_at_the_horizon(car, race):
    plan = plan_speed(straight(400), 40.0, car, replace(race, horizon_s=2.0))
    assert plan.time_s[0] == 0
    assert (np.diff(plan.time_s) > 0).all()
    assert plan.time_s[-1] <= 2.0
    assert len(plan.path) == len(plan.speed_cm_s) == len(plan.time_s)
    # About 2 s at up to 60 cm/s.
    assert 80 < plan.path[-1, 0] <= 120


def test_driving_commands_are_never_too_weak_to_move_the_car(car, race):
    for speed in (0, 10, 30, 60):
        for path in (straight(12), straight(60), bend(5, 8, 170), bend(20, 8, 170)):
            plan = plan_speed(path, speed, car, race)
            assert plan.target_pct == 0 or plan.target_pct >= race.min_drive_pct


def test_uneven_dashes_are_not_bends(car, race):
    path = straight(60)
    path[:, 1] += np.random.default_rng(0).normal(0, 0.15, len(path))
    wobbly = plan_speed(path, 40.0, car, race).speed_cm_s
    assert wobbly.max() > 0.8 * plan_speed(straight(60), 40.0, car, race).speed_cm_s.max()


def test_a_slower_car_response_brakes_earlier(car, race):
    path = bend(24, 8, 170)
    quick = plan_speed(path, 45.0, car, race).target_pct
    slow = plan_speed(path, 45.0, replace(car, command_latency_s=0.35), race).target_pct
    assert slow < quick


def test_bad_settings_are_rejected(race, tmp_path):
    with pytest.raises(ValueError, match="positive"):
        replace(race, max_brake_cm_s2=0)
    with pytest.raises(ValueError, match="min_drive_pct"):
        replace(race, min_drive_pct=120)
    path = tmp_path / "race.yaml"
    path.write_text("race: {horizon_s: 3}")
    with pytest.raises(ValueError, match="missing keys"):
        load_race_config(path)


def test_without_measurements_speed_is_in_proportion(car, race):
    race = replace(race, measured_speeds=[])
    assert speed_at(50, car, race) == pytest.approx(30)
    assert speed_at(5, car, race) == 0                 # too weak to move
    assert command_for(30, car, race) == pytest.approx(50)


def test_two_measured_speeds_replace_the_guess(car, race):
    measured = replace(race, measured_speeds=[[30, 10], [80, 60]])
    assert speed_at(30, car, measured) == pytest.approx(10)
    assert speed_at(100, car, measured) == pytest.approx(80)
    assert speed_at(10, car, measured) == speed_at(0, car, measured) == 0
    assert command_for(35, car, measured) == pytest.approx(55)
    assert plan_speed(straight(400), 60, car, measured).speed_cm_s.max() > car.max_speed_cm_s


@pytest.mark.parametrize("points", [[[30, 10]], [[80, 60], [30, 10]], [[30, 10], [80, 10]]])
def test_impossible_measurements_are_rejected(race, points):
    with pytest.raises(ValueError, match="measured_speeds"):
        replace(race, measured_speeds=points)
