import csv
import ctypes
import socket
import sys
import time
from dataclasses import replace

import cv2
import numpy as np
import pytest

from src.car import start_power
from src.car.broken_picture import is_broken
from src.car.camera_stream import (CameraStream, VideoLostError, open_car_video,
                                   set_ffmpeg_option)
from src.car.fake_car import FakeCar, decode_packet
from src.car.link import (NO_THROTTLE, CarBusyError, CarLink, build_packet, load_link_config,
                          only_program, throttle_byte)
from src.car.session import drive
from src.car.start_power import StartPower
from src.control.keyboard import english
from src.control.lane_driver import LaneDriver, load_driver_config
from src.core.config import as_real_car, load_config
from src.recorder.run_recorder import RunRecorder, Telemetry
from src.sim.simulator import Simulator
from src.sim.track import load_track
from tests.conftest import ROOT, damage
from tools.car import (check, connect, find_motor_start, make_fake, measure_latency,
                       motor_test_settings, why_no_video)

ONE_BYTE = 4  # % of speed. One step of the motor power is about 6 %


@pytest.fixture(scope="module")
def config():
    return load_link_config(ROOT / "configs" / "real.yaml")


@pytest.fixture
def receiver():
    """Plays the car's UDP port."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(1.0)
        yield sock


def local(config, receiver):
    return replace(config, ip="127.0.0.1", port=receiver.getsockname()[1])


def collect(receiver, config, seconds):
    end, commands = time.monotonic() + seconds, []
    while time.monotonic() < end:
        commands.append(decode_packet(config, receiver.recv(64)))
    return commands


# Packets

def test_packets_match_the_course_starter_code(config):
    # Produced by build_packet(steering, throttle) in beginner_car_control.py.
    straight, forward = (0x80, 0x80), (0x80, 0x95)
    for (steer, throttle), command in ((straight, (50, 0)), (forward, (50, 30)),
                                       ((0x20, 0x80), (0, 0)), ((0xE0, 0x80), (100, 0))):
        expected = bytearray.fromhex("ca47d5000000000066808080000080 99")
        expected[9], expected[10], expected[14] = steer, throttle, steer ^ throttle ^ 0x80
        assert build_packet(config, *command) == bytes(expected)


def test_every_speed_sends_enough_power_to_move(config):
    """The slowest command on our car was too weak: the car crawled, stopped, or never started."""
    start, full = config.motor_start_byte, config.full_speed_byte
    assert throttle_byte(config, 0) == NO_THROTTLE
    assert [throttle_byte(config, pct) for pct in (1, 50, 100)] == [start, (start + full) / 2, full]
    assert throttle_byte(config, -1) == 2 * NO_THROTTLE - start
    # The extra power helps slow speeds and changes nothing at the top.
    assert [throttle_byte(config, pct, extra=4) for pct in (0, 1, 100)] == [
        NO_THROTTLE, start + 4, full]
    assert throttle_byte(config, 1, extra=99) == full
    assert throttle_byte(config, -1, extra=4) == 2 * NO_THROTTLE - start - 4


def test_damaged_packets_are_ignored(config):
    packet = bytearray(build_packet(config, 20, 30))
    assert decode_packet(config, bytes(packet)) == pytest.approx((20, 30), abs=ONE_BYTE)
    packet[9] ^= 1
    assert decode_packet(config, bytes(packet)) is None
    assert decode_packet(config, b"short") is None


def test_swapped_bytes_reverse_the_directions(config):
    swapped = replace(config, steer_left_byte=192, steer_right_byte=64, motor_start_byte=112,
                      full_speed_byte=96)
    packet = build_packet(swapped, 0, 100)
    assert (packet[9], packet[10]) == (192, 96)
    assert throttle_byte(swapped, 1, extra=4) == 108
    for speed in (-60, 60):
        assert decode_packet(swapped, build_packet(swapped, 50, speed))[1] == \
            pytest.approx(speed, abs=ONE_BYTE)


@pytest.mark.parametrize("change", [{"steer_center_byte": 20}, {"full_speed_byte": 300},
                                    {"video_transport": "http"}, {"watchdog_s": 0},
                                    {"max_speed_pct": 120}, {"motor_start_byte": 170},
                                    {"motor_start_byte": 120}])
def test_bad_link_settings_are_rejected(config, change):
    with pytest.raises(ValueError):
        replace(config, **change)


# Commands

def test_command_is_repeated_then_the_watchdog_stops_it(config, receiver):
    config = local(config, receiver)
    with CarLink(config) as link:
        link.send(80, 30)
        sent_s = time.monotonic()
        while decode_packet(config, receiver.recv(64))[1] > 0:
            pass
        assert time.monotonic() - sent_s < 0.4  # 0.3 s and one repeat, plus slack
        link.send(80, 30)
        commands = collect(receiver, config, 0.8)
    speeds = [speed for _, speed in commands]
    assert speeds[0] == pytest.approx(30, abs=ONE_BYTE)
    moving = sum(speed > 0 for speed in speeds)
    assert 6 <= moving <= 10
    assert not any(speeds[moving:])


def test_speed_is_capped(config, receiver):
    config = local(config, receiver)
    with CarLink(config) as link:
        link.send(50, 100)
        assert decode_packet(config, receiver.recv(64))[1] <= config.max_speed_pct + 2
        with pytest.raises(ValueError, match="finite"):
            link.send(float("nan"), 10)


def test_leaving_the_block_stops_the_car_even_after_a_crash(config, receiver):
    config = local(config, receiver)
    with pytest.raises(RuntimeError), CarLink(config) as link:
        link.send(80, 30)
        link.go_silent(True)
        raise RuntimeError("crash")
    receiver.setblocking(False)
    commands = []
    while True:
        try:
            commands.append(decode_packet(config, receiver.recv(64)))
        except BlockingIOError:
            break
    assert len(commands) >= 8
    assert commands[-7:] == [(50.0, 0.0)] * 7


def test_ctrl_c_while_closing_still_stops_the_car(config, receiver, monkeypatch):
    config = local(config, receiver)
    link = CarLink(config)
    link.send(80, 30)

    def interrupted(_):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr("src.car.link.time.sleep", interrupted)
        with pytest.raises(KeyboardInterrupt):
            link.close()
    receiver.setblocking(False)
    last = None
    while True:
        try:
            last = receiver.recv(64)
        except BlockingIOError:
            break
    assert decode_packet(config, last) == (50.0, 0.0)


def test_network_error_is_reported_and_does_not_crash(config):
    with CarLink(replace(config, ip="256.0.0.1")) as link:
        link.send(50, 10)
        assert link.error


def test_only_one_program_drives_the_car():
    with only_program():
        with pytest.raises(CarBusyError, match="Another program"), only_program():
            pass
    with only_program():
        pass


def test_values_measured_on_the_real_car_replace_the_simulated_ones(tmp_path):
    simulated = load_config(ROOT / "configs/sim.yaml")
    path = tmp_path / "real.yaml"
    path.write_text("car: {command_latency_s: 0.3, max_steer_left_deg: 15}")
    real = as_real_car(simulated, path)
    assert (real.car.command_latency_s, real.car.max_steer_left_deg) == (0.3, 15)
    assert real.car.wheelbase_cm == simulated.car.wheelbase_cm
    path.write_text("car: {speed_of_light: 3}")
    with pytest.raises(ValueError, match="speed_of_light"):
        as_real_car(simulated, path)
    assert as_real_car(simulated, ROOT / "configs/real.yaml").car.command_latency_s > 0.15


@pytest.mark.parametrize("keys, letter", [
    ((ord("g"), ord("G"), 0x5E2, 0xF2, 0xCF2, 0x100000 + ord("g")), "g"),  # ע in three encodings
    ((ord("w"), ord("'")), "w"), ((0x5E9, 0xF9), "a"), ((ord("/"),), "q"), ((ord(" "),), " ")])
def test_keys_work_with_a_hebrew_keyboard(keys, letter):
    assert {chr(english(key)) for key in keys} == {letter}
    assert english(-1) == -1


def test_missing_video_names_the_reason(config, monkeypatch):
    here = replace(config, ip="127.0.0.1")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as camera:
        camera.bind(("127.0.0.1", 0))
        monkeypatch.setattr("tools.car.CAMERA_PORT", camera.getsockname()[1])
        assert "does not answer" in why_no_video(here)
        camera.listen()
        assert "phone still uses it" in why_no_video(here)
    monkeypatch.setattr("tools.car.socket.socket.getsockname", lambda _: ("192.168.1.7", 5))
    assert "not on the car's Wi-Fi (its address is 192.168.1.7)" in why_no_video(config)


# Power to start moving

def pictures(count, moving, rng=np.random.default_rng(0)):
    scene = rng.integers(0, 255, (45, 400), np.uint8).repeat(8, 0).repeat(8, 1)
    for k in range(count):
        shift = 8 * k if moving else 0
        yield np.dstack([scene[:, shift:shift + 640]] * 3)


def watch(power, start_s, speed, frames):
    seen = []
    for k, frame in enumerate(frames):
        seen.append(power.see(start_s + k / 25, frame, speed))
    return seen


def test_power_rises_until_the_car_moves():
    power = StartPower()
    standing = watch(power, 0, 30, pictures(40, moving=False))
    assert not any(standing[:15])                # first give it a moment to react
    assert standing[-1] >= 5
    assert np.diff(standing).max() == 1
    moving = watch(power, 1.6, 30, pictures(40, moving=True))
    assert 0 < moving[-1] < standing[-1]         # what was added while the video was late is taken back
    assert len(set(moving[10:])) == 1


def test_power_does_not_rise_without_a_reason():
    power = StartPower()
    assert not any(watch(power, 0, 30, pictures(60, moving=True)))
    assert not any(watch(power, 3, 0, pictures(60, moving=False)))


def test_extra_power_has_a_limit_and_is_forgotten_after_a_rest():
    power = StartPower()
    assert watch(power, 0, 30, pictures(100, moving=False))[-1] == start_power.MAX_EXTRA
    rest = watch(power, 4, 0, pictures(100, moving=False))
    assert rest[10] == start_power.MAX_EXTRA and rest[-1] == 0


def test_a_car_that_needs_more_power_starts_by_itself(config):
    sim = load_config(ROOT / "configs/sim.yaml")
    k = sim.camera
    sim = replace(sim, image=replace(sim.image, noise_std=0.0),
                  camera=replace(k, width_px=640, height_px=360, fx_px=k.fx_px / 2,
                                 fy_px=k.fy_px / 2, cx_px=320, cy_px=180))
    stiff = replace(config, ip="127.0.0.1", port=0, motor_start_byte=152)
    fake = FakeCar(Simulator(sim, load_track(ROOT / "tracks/pink_1.yaml")), stiff)
    ours = replace(config, ip="127.0.0.1", port=fake.address[1])
    with connect(ours, lambda: fake) as (link, stream):
        for _ in range(60):
            link.watch(*stream.read(5))
            link.send(50, 30)
            if fake.sim.ground_truth().speed_cm_s > 3:
                break
        assert fake.sim.ground_truth().speed_cm_s > 3


# Video

def test_video_is_opened_without_waiting(config, monkeypatch):
    opened = []
    monkeypatch.setattr("src.car.camera_stream.cv2.VideoCapture", lambda *args: opened.append(args))
    monkeypatch.setattr("src.car.camera_stream.set_ffmpeg_option",
                        lambda name, value: opened.append((name, value)))
    open_car_video(config)
    settings = opened[-1][2]
    # Each decoding thread keeps one more picture back.
    assert settings[settings.index(cv2.CAP_PROP_N_THREADS) + 1] == 1
    options = dict(opened[:-1])["OPENCV_FFMPEG_CAPTURE_OPTIONS"]
    assert "rtsp_transport;udp" in options and "reorder_queue_size;0" in options


class ScriptedCapture:
    def __init__(self, frames, pause_s=0.0):
        self.frames, self.pause_s = list(frames), pause_s

    def isOpened(self):  # noqa: N802
        return True

    def read(self):
        time.sleep(self.pause_s)
        return (True, self.frames.pop(0)) if self.frames else (False, None)

    def get(self, what):
        return 40.0 * len(self.frames)

    def release(self):
        pass


def test_only_the_newest_frame_is_returned_once():
    frames = [np.full((4, 4, 3), k, np.uint8) for k in range(5)]
    with CameraStream(lambda: ScriptedCapture(frames), 25, 0.1) as stream:
        time.sleep(0.2)
        assert stream.read()[1][0, 0, 0] == 4
        with pytest.raises(VideoLostError):
            stream.read()


def test_after_a_gap_the_newest_frame_is_taken_and_not_the_first():
    """Wi-Fi holds frames up and then delivers them all together, the oldest first."""
    frames = [np.full((2, 2, 3), n, np.uint8) for n in range(4)]

    class HeldUp(ScriptedCapture):
        def read(self):
            time.sleep(0.15 if len(self.frames) == 3 else 0.003)
            return super().read()

    with CameraStream(lambda: HeldUp(list(frames)), 25, 0.5) as stream:
        assert stream.read()[1][0, 0, 0] == 0
        assert stream.read()[1][0, 0, 0] == 3


def test_the_camera_says_when_it_took_the_picture():
    frames = [np.zeros((4, 4, 3), np.uint8)] * 3
    with CameraStream(lambda: ScriptedCapture(frames, 0.02), 25, 0.5) as stream:
        stream.read()
        assert stream.camera_ms == 80


def test_video_reconnects():
    frame = np.zeros((4, 4, 3), np.uint8)
    with CameraStream(lambda: ScriptedCapture([frame]), 25, 0.1) as stream:
        stream.read()
        stream.read(timeout_s=2.0)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows keeps two environments")
def test_video_options_reach_the_ffmpeg_library():
    set_ffmpeg_option("OPENCV_TEST_OPTION", "udp")
    getenv = ctypes.cdll.msvcrt.getenv
    getenv.restype = ctypes.c_char_p
    assert getenv(b"OPENCV_TEST_OPTION") == b"udp"


# Recording

def test_run_files_have_one_row_per_frame(tmp_path):
    frame = np.zeros((90, 160, 3), np.uint8)
    with RunRecorder(tmp_path / "run", 25, (str(ROOT / "configs/real.yaml"),)) as recorder:
        for k in range(4):
            recorder.add(100 + k / 25, frame, frame, 52.4, 30, Telemetry(0.12, -1.8, mode="chain"))
    rows = list(csv.reader(open(tmp_path / "run" / "commands.csv")))
    assert rows[:3] == [["time", "frame", "wheel", "speed"], ["0.000", "0", "52", "30"],
                        ["0.040", "1", "52", "30"]]
    telemetry = list(csv.reader(open(tmp_path / "run" / "telemetry.csv")))
    assert telemetry[0] == ("time,frame,goal_x,lane_offset,d_vis_cm,curvature,confidence,"
                            "latency_ms,mode,obstacle_kind,obstacle_conf,behavior,camera_ms").split(",")
    assert telemetry[1][2:4] == ["0.12", "-1.8"] and telemetry[1][8:] == ["chain", "", "", "", "0"]
    for name in ("raw.mp4", "overlay.mp4"):
        video = cv2.VideoCapture(str(tmp_path / "run" / name))
        assert video.get(cv2.CAP_PROP_FRAME_COUNT) == len(rows) - 1 == 4
    assert (tmp_path / "run" / "real.yaml").exists()


def test_dropped_frames_keep_numbers_in_step_with_the_video(tmp_path, monkeypatch):
    monkeypatch.setattr("src.recorder.run_recorder.QUEUE_FRAMES", 1)
    frame = np.zeros((720, 1280, 3), np.uint8)
    with RunRecorder(tmp_path / "run", 25) as recorder:
        for k in range(50):
            recorder.add(k / 25, frame, frame, 50, 0, Telemetry())
    with open(tmp_path / "run" / "commands.csv") as file:
        numbers = [int(row["frame"]) for row in csv.DictReader(file)]
    assert recorder.dropped > 0
    assert numbers == list(range(50 - recorder.dropped))


def test_recording_failure_is_reported_and_does_not_hang(tmp_path):
    with RunRecorder(tmp_path / "run", 25) as recorder:
        for k in range(100):
            recorder.add(k / 25, None, None, 50, 0, Telemetry())
    assert recorder.error


# Whole program against the fake car, in real time

class ScriptedWindow:
    """Presses keys at given frame numbers, then quits."""

    def __init__(self, keys, frames, on_frame=lambda index: None):
        self.keys, self.frames, self.on_frame, self.index = keys, frames, on_frame, 0

    def show(self, image):
        self.index += 1
        self.on_frame(self.index)
        return ord("q") if self.index >= self.frames else ord(self.keys.get(self.index, "\0"))

    def key(self):
        return -1


@pytest.fixture
def rig(config, monkeypatch):
    monkeypatch.chdir(ROOT)
    link_config, fake = make_fake(config)
    settings = load_driver_config("configs/driver.yaml")
    sim = fake.sim.config
    return link_config, fake, lambda: LaneDriver(settings, sim.car, sim.camera)


def run(rig, tmp_path, window, by_camera):
    link_config, fake, make_driver = rig
    with connect(link_config, lambda: fake) as (link, stream):
        stream.read(10)
        with RunRecorder(tmp_path / "run", 25) as recorder:
            drive(stream, link, window, recorder, make_driver if by_camera else None)
    with open(tmp_path / "run" / "telemetry.csv") as file:
        telemetry = list(csv.DictReader(file))
    with open(tmp_path / "run" / "commands.csv") as file:
        return list(csv.DictReader(file)), telemetry


def test_camera_drives_only_after_go_and_space_stops_it(rig, tmp_path):
    commands, telemetry = run(rig, tmp_path, ScriptedWindow({10: "g", 160: " "}, 200), True)
    speeds = [int(row["speed"]) for row in commands]
    assert not any(speeds[:10])
    assert all(speeds[12:150])
    assert not any(speeds[160:])
    assert telemetry[100]["mode"] in ("chain", "wall")
    assert abs(float(telemetry[100]["lane_offset"])) < 2
    fake = rig[1]
    assert fake.sim.ground_truth().progress_cm > 50
    assert fake.lane_exits == 0
    assert fake.sim.ground_truth().speed_cm_s < 1


def test_driving_by_keyboard(rig, tmp_path):
    commands, _ = run(rig, tmp_path, ScriptedWindow({2: "w", 3: "W", 4: "w", 5: "d"}, 30), False)
    assert (commands[-1]["wheel"], commands[-1]["speed"]) == ("60", "15")
    assert rig[1].sim.ground_truth().progress_cm > 2


def cut_video(fake, broken, seconds):
    """The car goes on receiving commands, but no picture comes out. Returns its speeds then."""
    real_read, speeds = fake.read, []

    def read():
        while broken and time.monotonic() < broken[0] + seconds:
            for command in fake._receive():
                fake.sim.send(*command)
            fake.sim.advance()
            time.sleep(0.04)
            speeds.append(fake.sim.ground_truth().speed_cm_s)
        return real_read()

    fake.read = read
    return speeds


def lose_video(rig, tmp_path, seconds, **settings):
    link_config, fake, make_driver = rig
    broken = []
    speeds = cut_video(fake, broken, seconds)
    window = ScriptedWindow({5: "g"}, 110,
                            lambda k: broken.append(time.monotonic()) if k == 60 else None)
    with connect(link_config, lambda: fake) as (link, stream):
        stream.read(10)
        with RunRecorder(tmp_path / "run", 25) as recorder:
            cuts = drive(stream, link, window, recorder, make_driver, 1.0, **settings)
    with open(tmp_path / "run" / "commands.csv") as file:
        return speeds, [int(row["speed"]) for row in csv.DictReader(file)], cuts


def test_a_short_cut_does_not_stop_the_car(rig, tmp_path):
    speeds, commands, cuts = lose_video(rig, tmp_path, 0.4)
    assert min(speeds) > 5
    assert commands[-1] > 0
    assert max(cuts) == pytest.approx(0.45, abs=0.15)


def test_lost_video_stops_the_car_until_go(rig, tmp_path):
    speeds, commands, _ = lose_video(rig, tmp_path, 2.2)
    assert speeds[0] > 5 and speeds[-1] < 3
    assert commands[40] > 0
    assert commands[-1] == 0


def test_going_on_after_lost_video_can_be_allowed(rig, tmp_path):
    speeds, commands, _ = lose_video(rig, tmp_path, 2.2, resume_s=5.0)
    assert speeds[-1] < 3
    assert commands[-1] > 0


def test_not_after_too_long(rig, tmp_path):
    assert lose_video(rig, tmp_path, 2.2, resume_s=0.5)[1][-1] == 0


def break_video(rig, tmp_path, seconds):
    """Pictures go on coming, but damaged. Returns what the driver looked at, how fast the car was
    then, and the two saved tables."""
    link_config, fake, make_driver = rig
    broken, looked_at, speeds = [], [], []
    real_read = fake.read

    def read():
        ok, frame = real_read()
        if broken and time.monotonic() < broken[0] + seconds:
            speeds.append(fake.sim.ground_truth().speed_cm_s)
            return ok, damage(frame, seed=len(speeds))
        return ok, frame

    def watched_driver():
        driver = make_driver()
        decide = driver.decide
        driver.decide = lambda time_s, frame: (looked_at.append(frame), decide(time_s, frame))[1]
        return driver

    fake.read = read
    window = ScriptedWindow({5: "g"}, 140,
                            lambda k: broken.append(time.monotonic()) if k == 60 else None)
    return looked_at, speeds, *run((link_config, fake, watched_driver), tmp_path, window, True)


def test_a_broken_picture_does_not_steer_the_car(rig, tmp_path):
    looked_at, speeds, _, rows = break_video(rig, tmp_path, 0.5)
    assert len(speeds) > 8 and min(speeds) > 5
    assert not any(is_broken(frame) for frame in looked_at)
    assert sum(row["mode"] == "broken" for row in rows) >= len(speeds) - 2
    assert rig[1].lane_exits == 0 and rows[-1]["mode"] in ("chain", "wall")


def test_after_a_broken_picture_only_the_second_good_one_steers_again(rig, tmp_path):
    """The first one is built on the damage, also where the damage cannot be seen any more."""
    link_config, fake, make_driver = rig
    good = fake.read()[1]

    class Stream:
        pictures = iter([good] * 6 + [damage(good)] + [good] * 6)
        camera_ms = 0

        def read(self, timeout_s):
            return time.monotonic(), next(self.pictures)

    with connect(link_config, lambda: fake) as (link, _), RunRecorder(tmp_path / "run", 25) as recorder:
        drive(Stream(), link, ScriptedWindow({1: "g"}, 13), recorder, make_driver)
    with open(tmp_path / "run" / "telemetry.csv") as file:
        broken = [row["mode"] == "broken" for row in csv.DictReader(file)]
    assert broken == [False] * 6 + [True] * 2 + [False] * 5


def test_the_command_is_sent_before_the_picture_is_drawn(rig, tmp_path, monkeypatch):
    """Drawing takes time, and the car should not wait for it."""
    link_config, fake, make_driver = rig
    happened = []

    def note(what, function):
        return lambda *args: (happened.append(what), function(*args))[1]

    def watched_driver():
        driver = make_driver()
        driver.decide = note("decided", driver.decide)
        return driver

    monkeypatch.setattr(CarLink, "send", note("sent", CarLink.send))
    monkeypatch.setattr("src.car.session.draw_lane", note("drawn", lambda picture, *_: picture))
    run((link_config, fake, watched_driver), tmp_path, ScriptedWindow({2: "g"}, 10), True)
    assert "drawn" in happened
    assert all(after == "sent" for now, after in zip(happened, happened[1:]) if now == "decided")


def test_after_a_second_of_broken_pictures_the_car_waits_for_a_good_one(rig, tmp_path):
    _, speeds, commands, rows = break_video(rig, tmp_path, 2.0)
    assert speeds[0] > 5 and speeds[-1] < 3
    assert rows[-1]["mode"] in ("chain", "wall") and int(commands[-1]["speed"]) > 0
    assert rig[1].lane_exits == 0


def test_check_lists_only_what_failed(rig, tmp_path):
    link_config, fake, _ = rig
    answers = iter(["", "y", "n", "y", "?", "f", "n"])
    with connect(link_config, lambda: fake) as (link, stream):
        problems = check(link, stream, lambda _: next(answers), tmp_path / "check.jpg", link_config)
    assert len(problems) == 2
    assert "steer_left_byte" in problems[0] and "Wi-Fi" in problems[1]
    assert (tmp_path / "check.jpg").exists()


def test_check_does_not_trust_steps_after_the_motor_failed(rig, tmp_path):
    link_config, fake, _ = rig
    answers = iter(["", "y", "y", "y", "n"])
    with connect(link_config, lambda: fake) as (link, stream):
        problems = check(link, stream, lambda _: next(answers), tmp_path / "check.jpg", link_config)
    assert len(problems) == 2
    assert "Charge" in problems[0] and "not checked" in problems[1]


def test_check_reports_a_lost_connection_instead_of_asking(rig, tmp_path, monkeypatch):
    monkeypatch.setattr("tools.car.LOST_S", 0.5)
    link_config, fake, _ = rig
    real_read, questions = fake.read, []

    def read():
        return (False, None) if len(questions) >= 2 else real_read()

    def ask(question):
        questions.append(question)
        return "y"

    fake.read = read
    with connect(link_config, lambda: fake) as (link, stream):
        problems = check(link, stream, ask, tmp_path / "check.jpg", link_config)
    assert len(questions) == 2
    assert len(problems) == 1 and "lost during the 'right' step" in problems[0]


@pytest.mark.parametrize("answers, expected", [
    (["", "n", "f"], "from power 144. Nothing to change"),
    (["", "n", "n", "f"], "motor_start_byte: 152 and full_speed_byte: 168"),
    (["", "b"], "motor_start_byte: 112 and full_speed_byte: 96"),
    (["", *"nnnnnnnn"], "never moved")])
def test_motor_power_rises_until_it_moves(rig, answers, expected):
    link_config, fake, _ = rig
    link_config = motor_test_settings(link_config)
    replies = iter(answers)
    with connect(link_config, lambda: fake) as (link, stream):
        stream.read(10)
        assert expected in find_motor_start(link, stream, lambda _: next(replies))
    assert next(replies, None) is None


def test_motor_check_names_the_power_where_the_connection_fell(rig, monkeypatch):
    monkeypatch.setattr("tools.car.LOST_S", 0.5)
    link_config, fake, _ = rig
    real_read, questions = fake.read, []
    fake.read = lambda: (False, None) if len(questions) >= 2 else real_read()
    with connect(link_config, lambda: fake) as (link, stream):
        stream.read(10)
        result = find_motor_start(link, stream, lambda q: questions.append(q) or "n")
    assert "lost at power 144" in result


def test_latency_is_close_to_the_simulated_one(rig):
    link_config, fake, _ = rig
    with connect(link_config, lambda: fake) as (link, stream):
        delays = measure_latency(link, stream, 30)
    assert len(delays) >= 4
    simulated = fake.sim.config.car.command_latency_s
    assert simulated <= np.median(delays) <= simulated + 0.12
