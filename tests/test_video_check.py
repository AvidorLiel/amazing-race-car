import numpy as np
import pytest

from tests.conftest import damage
from tools.video_check import Result, advice, summarize, watch


def test_even_video_has_no_cuts():
    result = summarize([i * 0.04 for i in range(101)], 0.0, 4.0)
    assert result.fps == pytest.approx(25, abs=0.5)
    assert (result.cuts, result.longest_s) == (0, pytest.approx(0.04))


def test_a_cut_is_counted_also_at_the_end_and_with_no_picture_at_all():
    assert summarize([0.0, 0.04, 0.6, 0.64], 0.0, 0.7).cuts == 1
    assert summarize([0.0, 0.04], 0.0, 2.0).longest_s == pytest.approx(1.96)
    nothing = summarize([], 0.0, 5.0)
    assert (nothing.fps, nothing.cuts, nothing.longest_s) == (0, 1, 5.0)


GOOD, BAD, NONE = Result(25, 0, 0.1, 0), Result(12, 6, 1.5, 4.0), Result(0, 1, 10.0, 10.0)


def test_advice_names_the_better_transport():
    text = advice({("tcp", False): BAD, ("tcp", True): BAD,
                   ("udp", False): GOOD, ("udp", True): GOOD})
    assert "video_transport: udp" in text and "good enough" in text


def test_advice_blames_power_only_if_cuts_start_with_the_motor():
    text = advice({("tcp", False): GOOD, ("tcp", True): BAD,
                   ("udp", False): GOOD, ("udp", True): BAD})
    assert "motor" in text and "battery" in text


def test_advice_blames_wifi_if_everything_is_bad():
    text = advice({(t, m): BAD for t in ("tcp", "udp") for m in (False, True)})
    assert "Wi-Fi" in text


def test_the_motor_command_continues_while_the_video_is_stuck():
    from src.car.camera_stream import VideoLostError

    class Stuck:
        def read(self, timeout_s):
            raise VideoLostError("stuck")

    class Link:
        sent = 0

        def send(self, wheel, speed):
            self.sent += 1

    clock = iter(i * 0.1 for i in range(100))
    link = Link()
    result = watch(Stuck(), link, 30, 2.0, lambda: next(clock))
    assert result.cuts == 1 and link.sent >= 5


def test_pictures_that_lost_a_part_count_as_missing():
    whole = np.random.default_rng(0).integers(0, 256, (90, 160, 3), np.uint8).repeat(5, 0).repeat(5, 1)

    class Stream:
        time_s = 0.0

        def read(self, timeout_s):
            self.time_s += 0.04
            return self.time_s, damage(whole) if 1 < self.time_s < 2 else whole

    class Link:
        def send(self, wheel, speed):
            pass

    stream = Stream()
    result = watch(stream, Link(), 0, 3.0, lambda: stream.time_s)
    assert result.cuts == 1 and result.longest_s == pytest.approx(1.0, abs=0.1)


def test_no_video_at_all_is_worse_than_many_cuts():
    text = advice({("tcp", False): BAD, ("tcp", True): BAD,
                   ("udp", False): NONE, ("udp", True): NONE})
    assert "video_transport: tcp" in text
