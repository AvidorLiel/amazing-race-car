"""How far did the car drive between two pictures, and is it faster than its settings say?"""
import math

import cv2
import numpy as np
import pytest

from src.core.types import Pose
from src.perception.bev import BirdsEyeView
from src.perception.ink import find_ink
from src.perception.road import region_of_interest
from src.perception.speedometer import SHRINK, Speedometer, distances, motion_between
from src.sim.camera import GroundCamera
from src.sim.late_video import PICTURE_S, arrivals, recorded_hold_ups
from src.sim.track import load_track
from tests.conftest import ROOT


class Board:
    """The lines that the camera of a car sees from any place on our white board."""

    def __init__(self, config):
        self.track = load_track(ROOT / "tracks" / "white_1.yaml")
        self._sheet, self._camera = self.track.render(20.0), GroundCamera(config.camera)
        self._view = BirdsEyeView(config.camera, (config.camera.width_px, config.camera.height_px))
        self.floor = region_of_interest(self._view)

    def pose(self, along_cm):
        step = round(along_cm / self.track.step_cm) % len(self.track.centerline)
        return Pose(*self.track.centerline[step].tolist(), float(self.track.headings[step]))

    def lines(self, pose):
        return find_ink(self._view.warp(self._camera.render(self._sheet, 20.0, pose)),
                        self._view.visible)


@pytest.fixture(scope="module")
def board(config):
    return Board(config)


def drive(pose, cm, turn_deg=0.0):
    turn = math.radians(turn_deg)
    middle = pose.heading + turn / 2
    return Pose(pose.x + cm * math.cos(middle), pose.y + cm * math.sin(middle), pose.heading + turn)


@pytest.mark.parametrize("along_cm", [150.0, 240.0])
@pytest.mark.parametrize("driven_cm, turn_deg", [(0.0, 0.0), (1.6, 0.0), (3.3, 7.0), (5.0, -6.0)])
def test_the_lines_tell_how_far_the_car_drove(board, along_cm, driven_cm, turn_deg):
    start = board.pose(along_cm)
    before, now = board.lines(start), board.lines(drive(start, driven_cm, turn_deg))
    small, floor = (slice(None, None, SHRINK),) * 2, board.floor
    seen = motion_between(distances(before[small] > 0, floor[small]), (now & floor)[small] > 0,
                          guess_cm=1.5, turned=math.radians(turn_deg / 2))
    assert seen == pytest.approx(driven_cm, abs=0.25)


def race(board, real_share, taken_s, came_s, more_lines=0):
    """A car drives faster or slower than the driver thinks. Its pictures come late and unevenly."""
    meter = Speedometer()
    guess, before_s = Pose(0, 0, 0), 0.0
    for take_s, now_s in zip(taken_s, came_s):
        real = board.pose(150 + 28 * real_share * take_s)
        turned = math.remainder(real.heading - guess.heading, 2 * math.pi)
        guess = drive(guess, 28 * meter.share * (now_s - before_s), math.degrees(turned))
        road = cv2.dilate(board.lines(real), np.ones((21, 21), np.uint8))
        meter.see(now_s, board.lines(real) | more_lines, board.floor, road, guess)
        before_s = now_s
    return meter


@pytest.mark.parametrize("real_share", [0.65, 1.0, 1.35])
def test_it_finds_the_real_speed_also_when_pictures_come_unevenly(board, real_share):
    taken_s = PICTURE_S * np.arange(160)
    came_s = np.maximum.accumulate(taken_s + np.random.default_rng(1).uniform(0, 0.06, 160))
    came_s += 0.001 * np.arange(160)
    assert race(board, real_share, taken_s, came_s).measured == pytest.approx(real_share, rel=0.1)


@pytest.mark.parametrize("seed", [5, 8])
def test_pictures_that_come_as_late_as_in_our_race_do_not_make_the_car_look_faster(board, seed):
    """When the Wi-Fi holds pictures up, they come together: the car drove, and almost no time passed."""
    taken_s = PICTURE_S * np.arange(1, 100)
    came_s = arrivals(taken_s, recorded_hold_ups(5.0, seed))
    assert race(board, 1.0, taken_s, came_s).measured == pytest.approx(1.0, abs=0.07)


def test_things_behind_the_board_do_not_count(board):
    """The program flattens them as if they lay on the floor, so they move in another way than the lines."""
    chairs = np.zeros_like(board.lines(board.pose(0)))
    chairs[:150, :200:24] = chairs[:150, -200::24] = 1
    taken_s = PICTURE_S * np.arange(1, 100)
    assert race(board, 1.0, taken_s, taken_s, chairs).measured == pytest.approx(1.0, abs=0.07)


@pytest.mark.parametrize("real_cm, turn_deg", [(-0.3, 0.0), (-0.3, -1.0), (-1.0, -1.0)])
def test_backward_the_pictures_correct_the_place(board, real_cm, turn_deg):
    """Every time our car backs up it has another speed, so what the driver thinks can be far off."""
    def error_cm(meter, thought_cm=-0.6, pictures=20):
        real = place = board.pose(240)
        for k in range(1, pictures):
            real = drive(real, real_cm, turn_deg)
            place = drive(place, thought_cm, turn_deg * thought_cm / real_cm)
            if meter:
                place = meter.see(k * PICTURE_S, board.lines(real), board.floor, board.floor, place)
        return math.dist(place.position(), real.position())

    assert error_cm(Speedometer()) < 0.5 * error_cm(None)


def test_lines_that_only_go_along_the_road_give_no_answer(board):
    """Two straight borders look the same everywhere. A wrong answer is worse than none."""
    borders = np.zeros_like(board.floor)
    borders[:, 170:174] = borders[:, 290:294] = True
    small = (borders & board.floor)[::SHRINK, ::SHRINK]
    before = distances(small, board.floor[::SHRINK, ::SHRINK])
    assert motion_between(before, small, guess_cm=1.5, turned=0.0) is None


def test_a_standing_car_and_an_empty_floor_say_nothing_about_the_speed(board):
    meter, lines = Speedometer(), board.lines(board.pose(20.0))
    for k in range(20):
        meter.see(k * PICTURE_S, lines, board.floor, board.floor, Pose(1.3 * k, 0, 0))
    for k in range(20, 40):
        meter.see(k * PICTURE_S, np.zeros_like(lines), board.floor, board.floor, Pose(1.3 * k, 0, 0))
    assert meter.measured == 1.0
