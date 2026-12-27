import math
from dataclasses import replace

import numpy as np
import pytest

from src.car.fake_car import decode_packet
from src.car.link import CarLink, build_packet, load_link_config
from src.control.lane_driver import LaneDriver, load_driver_config, with_speed
from src.control.recovery import SafeLaneDriver, SafeRaceDriver, load_recovery_config
from src.core.types import Pose
from src.planning.speed_profile import load_race_config
from src.sim.car import CarModel
from src.sim.simulator import Simulator
from src.sim.track import load_track
from tests.conftest import ROOT
from tests.test_race_driver import FakeSegmenter, picture, straight
from tools.sim_race import our_car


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


def make(kind, config, rules=None, speed_pct=55):
    car = config.car
    settings = with_speed(load_driver_config(ROOT / "configs" / "driver.yaml"), speed_pct, car)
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
    assert car.speed_cm_s == pytest.approx(-config.car.backward_cm_s, abs=0.5)


# Getting back on the road

@pytest.mark.parametrize("kind", [SafeLaneDriver, SafeRaceDriver])
def test_no_backing_up_while_all_is_well(config, track, rules, kind):
    config = car_that_turns(config, 20)
    seen = drive(Simulator(config, track), make(kind, config, rules), 250)
    assert min(speed for speed, _, _ in seen) >= 0


def test_a_car_that_turns_too_wide_backs_up_and_goes_on(config, track, rules):
    config = car_that_turns(config, 26)
    plain = drive(Simulator(config, track), make(LaneDriver, config), 420)
    safe = drive(Simulator(config, track), make(SafeRaceDriver, config, rules), 600)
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


def test_all_tries_together_do_not_take_it_far_back(config, track, rules):
    """Backing up took our car off the board three times."""
    config = car_that_turns(config, 20)
    sim, driver = Simulator(config, track), make(SafeRaceDriver, config, rules)
    drive(sim, driver, 50)
    seen = drive(sim, driver, 350, change=lambda frame: frame * 0 + 128)
    assert seen[-1][:2] == (0, "lost")
    progress = [truth.progress_cm for _, _, truth in seen]
    assert max(progress) - progress[-1] < rules.max_back_cm + 6


def test_what_the_camera_sees_wins_over_the_memory(config, track, rules):
    """The memory depends on a guess of how the car moved. When it was wrong, our car braked and
    backed up in the middle of the road."""
    config = car_that_turns(config, 20)
    driver = make(SafeRaceDriver, config, rules)
    driver.segmenter = FakeSegmenter(straight(30)[8:])
    driver.decide(0.04, picture(config, track))
    driver._path = np.column_stack([np.arange(-10, 30.0), np.full(40, 8.0)])
    assert not driver.is_outside()
    driver.estimate = replace(driver.estimate, confidence=0.0)
    assert driver.is_outside()


@pytest.mark.parametrize("turn_deg, goes_on", [(0, True), (12, True), (50, False)])
def test_a_wheel_over_the_line_is_no_reason_to_stop(config, track, rules, monkeypatch, turn_deg,
                                                    goes_on):
    """If it sees the road and points along it, driving on brings it back sooner."""
    config = car_that_turns(config, 20)
    turn, frame = np.radians(turn_deg), picture(config, track)
    driver = make(SafeRaceDriver, config, rules)
    driver.segmenter = FakeSegmenter(straight(30)[8:, :1] * [np.cos(turn), np.sin(turn)])
    monkeypatch.setattr(driver, "over_the_edge", lambda: 1.0)
    monkeypatch.setattr(driver, "way_over_the_edge", lambda: (3.0, 3.0))
    speeds = [driver.decide(k / 25, frame)[1] for k in range(1, 15)]
    assert (min(speeds) > 0) == goes_on


@pytest.mark.parametrize("most_cm, later_cm, goes_on", [(2.0, 0.0, True), (3.5, 0.0, False),
                                                        (2.0, 1.5, False)])
def test_it_does_not_back_up_when_the_way_ahead_leads_back(config, track, rules, monkeypatch, most_cm,
                                                           later_cm, goes_on):
    """27.12: after broken pictures our car cut a corner by 2 cm. The road was right in front of it, but
    it stopped, backed up, and fell off the board. Backing up is only for when driving on does not help."""
    config = car_that_turns(config, 20)
    turn, frame = np.radians(50), picture(config, track)
    driver = make(SafeRaceDriver, config, rules)
    driver.segmenter = FakeSegmenter(straight(30)[8:, :1] * [np.cos(turn), np.sin(turn)])
    monkeypatch.setattr(driver, "over_the_edge", lambda: 2.0)
    monkeypatch.setattr(driver, "way_over_the_edge", lambda: (most_cm, later_cm))
    speeds = [driver.decide(k / 25, frame)[1] for k in range(1, 15)]
    assert (min(speeds) > 0) == goes_on
    assert max(speeds) <= rules.reverse_pct or not goes_on       # slowly, until it is back


def test_the_way_ahead_is_measured_against_the_edge(config, track, rules):
    """The road is 6.4 cm to the left, so half the car is over the line. The way ahead leads back."""
    config = car_that_turns(config, 20)
    driver = make(SafeRaceDriver, config, rules)
    driver.segmenter = FakeSegmenter(straight(30)[8:] + [0, -6.4])
    driver.decide(0.04, picture(config, track))
    driver._path = np.column_stack([np.arange(-10, 40.0), np.full(50, -6.4)])   # also beside the car
    driver._choose_goal(0.04)
    most_cm, later_cm = driver.way_over_the_edge()
    assert 1.0 < most_cm < 3.0
    assert later_cm < 0.5


@pytest.mark.parametrize("side_cm, ours", [(-5.0, True), (5.5, True), (-13.0, False)])
def test_a_road_behind_a_border_is_ours_only_if_it_is_the_one_we_left(config, rules, side_cm, ours):
    """The car is outside and sees a road behind a border. It must get back to its own lane, and not into
    the one next to it."""
    config = car_that_turns(config, 20)
    driver, blank = make(SafeRaceDriver, config, rules), np.full((720, 1280, 3), 128, np.uint8)
    driver.segmenter = FakeSegmenter(straight(30)[8:])
    driver.decide(0.04, blank)
    seen = driver.segmenter.answer
    driver.segmenter.answer = replace(seen, center=seen.center + [0, side_cm], beside=True)
    driver.decide(0.08, blank)
    assert driver.estimate.found == ours
    assert driver.estimate.beside == ours


def test_at_the_start_no_road_behind_a_border_is_ours(config, rules):
    config = car_that_turns(config, 20)
    driver, blank = make(SafeRaceDriver, config, rules), np.full((720, 1280, 3), 128, np.uint8)
    driver.segmenter = FakeSegmenter(straight(30)[8:])
    driver.segmenter.answer = replace(driver.segmenter.answer, beside=True)
    driver.decide(0.04, blank)
    assert not driver.estimate.found
    assert driver.goal is None


def test_a_car_that_sees_the_road_beside_it_knows_that_it_is_outside(config, rules):
    """The road in the picture can lead straight to its nose, and still there is a border before it."""
    config = car_that_turns(config, 20)
    driver, blank = make(SafeRaceDriver, config, rules), np.full((720, 1280, 3), 128, np.uint8)
    driver.segmenter = FakeSegmenter(straight(30)[8:])
    driver.decide(0.04, blank)
    driver._path = np.column_stack([np.arange(-10, 30.0), np.full(40, 8.0)])
    assert not driver.is_outside()
    driver.estimate = replace(driver.estimate, beside=True)
    assert driver.is_outside()


def test_after_a_try_it_may_still_be_over_the_edge(config, track, rules, monkeypatch):
    """It sees the road and still has to turn back to it. If it stopped again at once, it would never
    get there. But when it gets worse, that is a new mistake."""
    config = car_that_turns(config, 20)
    frame, over_cm = picture(config, track), 1.0
    driver = make(SafeRaceDriver, config, rules)
    turn = np.radians(50)
    driver.segmenter = FakeSegmenter(straight(30)[8:, :1] * [np.cos(turn), np.sin(turn)])
    monkeypatch.setattr(driver, "over_the_edge", lambda: over_cm)
    monkeypatch.setattr(driver, "way_over_the_edge", lambda: (3.0, 3.0))
    modes = []
    for k in range(1, 400):
        driver.decide(k / 25, frame)
        modes.append(driver.mode)
        if modes[-2:] == ["settle", "road"]:
            break
    assert modes[-2:] == ["settle", "road"]
    later = [driver.decide((k + n) / 25, frame)[1] for n in range(1, 15)]
    assert min(later) > 0
    over_cm = 2.0
    for n in range(15, 25):
        driver.decide((k + n) / 25, frame)
    assert driver.mode in ("brake", "lost")


@pytest.mark.parametrize("backward_cm_s", [
    pytest.param(5, marks=pytest.mark.xfail(reason="after going on it takes the strip outside the border "
                                                   "for the road, and may not back up far enough to see")),
    7, 10, 15])
def test_it_gets_back_however_slowly_it_backs_up(config, rules, backward_cm_s):
    """In our recordings the car backed up at 4 to 16 cm/s, every time different. The driver thinks 10.
    When it believed its own guess, it stopped again and again at the same place and gave up."""
    config = our_car(replace(config, camera=car_that_turns(config, 20).camera))
    sim = Simulator(replace(config, car=replace(config.car, backward_cm_s=backward_cm_s)),
                    load_track(ROOT / "tracks" / "pink_2.yaml").reversed())
    seen = drive(sim, make(SafeRaceDriver, config, rules, speed_pct=40), 400)
    modes = [mode for _, mode, _ in seen]
    assert "reverse" in modes
    assert "lost" not in modes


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
