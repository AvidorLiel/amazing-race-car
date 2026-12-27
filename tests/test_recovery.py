import math
from dataclasses import replace

import pytest

from src.car.fake_car import decode_packet
from src.car.link import CarLink, build_packet, load_link_config
from src.control.lane_driver import LaneDriver, load_driver_config, with_speed
from src.control.recovery import SafeLaneDriver, SafeRaceDriver, load_recovery_config
from src.core.types import Pose
from src.planning.speed_profile import load_race_config
from src.sim.car import CarModel
from src.sim.simulator import Simulator
from tests.conftest import ROOT


@pytest.fixture(scope="module")
def rules():
    return load_recovery_config(ROOT / "configs" / "recovery.yaml")


@pytest.fixture(scope="module")
def link_config():
    return load_link_config(ROOT / "configs" / "real.yaml")


def car_that_turns(config, circle_cm):
    angle = math.degrees(math.atan(8 / circle_cm))
    c = config.camera
    camera = replace(c, width_px=640, height_px=360, fx_px=c.fx_px / 2, fy_px=c.fy_px / 2,
                     cx_px=320, cy_px=180)
    return replace(config, camera=camera, car=replace(config.car, max_steer_left_deg=angle,
                                                      max_steer_right_deg=angle))


def drive(sim, driver, frames, change=lambda frame: frame):
    """Returns (speed, mode, truth) for each frame."""
    seen = []
    for _ in range(frames):
        time_s, frame = sim.read()
        wheel, speed = driver.decide(time_s, change(frame))
        sim.send(wheel, speed)
        seen.append((speed, driver.mode, sim.ground_truth()))
    return seen


def make(kind, config, rules=None):
    car = config.car
    settings = with_speed(load_driver_config(ROOT / "configs" / "driver.yaml"), 55, car)
    if kind is LaneDriver:
        return LaneDriver(settings, car, config.camera)
    race = () if kind is SafeLaneDriver else (load_race_config(ROOT / "configs" / "race.yaml"),)
    return kind(settings, car, config.camera, *race, recovery=rules)


# Driving backward

def test_backward_reaches_the_car_and_has_its_own_limit(link_config):
    assert decode_packet(link_config, build_packet(link_config, 50, -30))[1] == \
        pytest.approx(-30, abs=4)
    with CarLink(replace(link_config, ip="127.0.0.1", port=9, max_reverse_pct=20)) as link:
        assert link.limit_speed(-80) == -20
        assert link.limit_speed(200) == link_config.max_speed_pct
    with CarLink(replace(link_config, ip="127.0.0.1", port=9, max_reverse_pct=0)) as link:
        assert link.limit_speed(-80) == 0


def test_simulated_car_drives_backward(config):
    car = CarModel(config.car, Pose(0, 0, 0))
    for _ in range(100):
        car.command(50, -40)
        car.step(0.01)
    assert car.pose.x < -5


# Getting back on the road

@pytest.mark.parametrize("kind", [SafeLaneDriver, SafeRaceDriver])
def test_no_backing_up_while_all_is_well(config, track, rules, kind):
    config = car_that_turns(config, 20)
    seen = drive(Simulator(config, track), make(kind, config, rules), 250)
    assert min(speed for speed, _, _ in seen) >= 0


def test_a_car_that_turns_too_wide_backs_up_and_goes_on(config, track, rules):
    config = car_that_turns(config, 26)
    plain = drive(Simulator(config, track), make(LaneDriver, config), 420)
    safe = drive(Simulator(config, track), make(SafeRaceDriver, config, rules), 420)
    assert plain[-1][1] == "stop"
    assert any(mode == "reverse" for _, mode, _ in safe)
    assert safe[-1][2].progress_cm > plain[-1][2].progress_cm + 60


def test_it_gives_up_and_stands_still_when_the_road_is_gone(config, track, rules):
    config = car_that_turns(config, 20)
    sim, driver = Simulator(config, track), make(SafeLaneDriver, config, rules)
    drive(sim, driver, 50)
    before = sim.ground_truth().pose.position()
    seen = drive(sim, driver, 350, change=lambda frame: frame * 0 + 128)
    assert seen[-1][:2] == (0, "lost")
    assert all(speed <= 0 for speed, _, _ in seen[30:])
    backed = max(math.dist(before, truth.pose.position()) for _, _, truth in seen)
    assert backed < rules.max_tries * (rules.max_back_cm + 6) + 20


def test_it_stands_still_before_changing_direction(config, track, rules):
    config = car_that_turns(config, 26)
    seen = drive(Simulator(config, track), make(SafeRaceDriver, config, rules), 300)
    speeds = [speed for speed, _, _ in seen]
    first = next(i for i, speed in enumerate(speeds) if speed < 0)
    assert speeds[first - 5:first] == [0] * 5


def test_it_looks_again_before_it_backs_up(config, track, rules):
    """27.12: our car stopped in the middle of the road, then backed up off the board."""
    config = car_that_turns(config, 20)
    sim, driver = Simulator(config, track), make(SafeRaceDriver, config, rules)
    drive(sim, driver, 15)
    for _ in range(60):                                  # nothing to see, until it brakes
        drive(sim, driver, 1, change=lambda frame: frame * 0 + 128)
        if driver.mode == "brake":
            break
    assert driver.mode == "brake"
    seen = drive(sim, driver, 100)
    assert all(speed >= 0 for speed, _, _ in seen)
    assert seen[-1][2].progress_cm > seen[0][2].progress_cm + 20
