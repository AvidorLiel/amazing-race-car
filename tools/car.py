"""Connect to the real car. First join the car's Wi-Fi.

    python -m tools.car check              wheels in the air: is everything wired correctly?
    python -m tools.car motor              wheels in the air: how much power moves the motor?
    python -m tools.car drive              drive by keyboard
    python -m tools.car drive --camera     drive by camera only (press G to start)
    python -m tools.car drive --race       by camera, following the borders of the road
    python -m tools.car latency            on the floor: command-to-picture delay

Add --fake to practice on a simulated car. `drive` saves the run in runs/<time>/.

Keys: SPACE stop, Q or Esc quit, G go (with --camera).
By hand: A/D steer, C center, W/S faster/slower.
Click the window first.
"""
from __future__ import annotations

import argparse
import socket
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import median

import cv2
import numpy as np

from src.car.camera_stream import CameraStream, Capture, VideoLostError, open_car_video
from src.car.fake_car import FakeCar
from src.car.link import (NO_THROTTLE, CarBusyError, CarLink, LinkConfig, load_link_config,
                          only_program)
from src.car.start_power import small_floor
from src.car.session import LiveWindow, drive
from src.control.lane_driver import LaneDriver
from src.core.config import MY_CAR, CarConfig, as_real_car, load_config, settings_files
from src.core.types import WHEEL_STRAIGHT
from src.recorder.run_recorder import RunRecorder, new_run_folder
from src.sim.simulator import Simulator
from src.sim.track import load_track
from src.web.drivers import RACE_CONFIG, RECOVERY_CONFIG, HeldButtons, build_driver

SIM_CONFIG, LINK_CONFIG, DRIVER_CONFIG = ("configs/sim.yaml", "configs/real.yaml",
                                          "configs/driver.yaml")
FIRST_FRAME_S = 15.0
PULSE_S, REST_S, PULSES = 0.3, 1.5, 5
MIN_MOTION = 0.05  # gray levels above the normal flicker of a still picture


@dataclass(frozen=True)
class Step:
    name: str
    wheel: float
    speed: float
    question: str
    good: str               # the answer that means it works
    fixes: dict[str, str]   # any other answer -> what to do
    silent: bool = False


SWAP_STEERING = "Swap steer_left_byte and steer_right_byte in configs/real.yaml."
CHECK_STEPS = (
    Step("left", 0, 0, "Did the front wheels turn LEFT? [y/n]", "y", {"n": SWAP_STEERING}),
    Step("right", 100, 0, "Did the front wheels turn RIGHT? [y/n]", "y", {"n": SWAP_STEERING}),
    Step("center", 50, 0, "Are the front wheels straight? [y/n]", "y",
         {"n": "Change steer_center_byte by 2-4 in configs/real.yaml and check again."}),
    Step("motor", 50, 30, "Rear wheels: [f]orward, [b]ackward or [n]ot at all?", "f",
         {"b": "Set motor_start_byte to 112 and full_speed_byte to 96 in configs/real.yaml.",
          "n": "The motor did not move. Charge the car and run: python -m tools.car motor"}),
    Step("losing the connection", 50, 30,
         "Did the wheels spin and then stop by themselves after about a second? [y/n]", "y",
         {"n": "The car does not stop when it loses Wi-Fi. Keep a hand ready, and drive slowly."},
         silent=True),
)
NOT_ON_ITS_WIFI = ("No video: this computer is not on the car's Wi-Fi (its address is {}). Click the "
                   "Wi-Fi sign near the clock and join WL_FPV_CAR_... Windows likes to go back to "
                   "the home Wi-Fi by itself. If a VPN is on, turn it off.")
CAMERA_SILENT = ("No video: this computer is on the car's Wi-Fi, but the camera does not answer. Turn "
                 "the car off and on, wait 20 seconds and try again. If it repeats, charge the car.")
CAMERA_BUSY = ("No video: the camera answers but sends no picture. Probably the phone still uses it. "
               "Close the phone app, turn off the phone's Wi-Fi, turn the car off and on, wait 20 "
               "seconds and try again.")
CAMERA_PORT = 554
CONNECTION_LOST = ("The connection was lost during the '{}' step, so it and the later steps were "
                   "not checked. Charge the car, make sure Windows is still on the car's Wi-Fi, "
                   "and run the check again.")
VIDEO_FROZE = "The picture froze for {:.0f} s during the '{}' step."
LOST_S, FROZEN_S = 8.0, 1.0
MOTOR_TOP_BYTE, MOTOR_STEP = 192, 8
ENOUGH_START_BYTE = 144      # motor_start_byte in configs/real.yaml
START_TO_FULL = 16           # from motor_start_byte to full_speed_byte


def hold(link: CarLink, wheel: float, speed: float, seconds: float) -> None:
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        link.send(wheel, speed)
        time.sleep(0.05)


def why_no_video(config: LinkConfig) -> str:
    """Follow the way to the camera, and name the first part of it that is broken."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect((config.ip, config.port))  # sends nothing, only asks Windows for the way
            address = probe.getsockname()[0]
        except OSError:
            address = "unknown"
    if address.split(".")[:2] != config.ip.split(".")[:2]:
        return NOT_ON_ITS_WIFI.format(address)
    try:
        socket.create_connection((config.ip, CAMERA_PORT), timeout=3).close()
    except OSError:
        return CAMERA_SILENT
    return CAMERA_BUSY


def check(link: CarLink, stream: CameraStream, ask: Callable[[str], str],
          picture: Path, config: LinkConfig) -> list[str]:
    """Walk through the steps and return what needs fixing."""
    problems = []
    if (frame := first_frame(stream)) is None:
        problems.append(why_no_video(config))
    else:
        picture.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(picture), frame)
        print(f"Video works: {frame.shape[1]}x{frame.shape[0]}, saved {picture}")
    ask("Hold the car with all wheels in the air, then press Enter. ")
    for step in CHECK_STEPS:
        hold(link, step.wheel, step.speed, 1.0)
        if step.silent:
            link.go_silent(True)
            time.sleep(2.0)
            link.go_silent(False)
        link.stop() if step.speed else link.send(step.wheel, 0)
        if link.error:
            problems.append(f"Cannot send commands: {link.error}")
            break
        if frame is not None:
            frozen_s = wait_for_new_picture(stream)
            if frozen_s is None:
                problems.append(CONNECTION_LOST.format(step.name))
                break
            if frozen_s > FROZEN_S:
                problems.append(VIDEO_FROZE.format(frozen_s, step.name))
        answer = ask_one_of(ask, step.question, (step.good, *step.fixes))
        link.stop()
        if answer != step.good:
            problems.append(step.fixes[answer])
            if step.name == "motor" and answer == "n":
                problems.append("Stopping on lost Wi-Fi was not checked: the motor must work first.")
                break
    return problems


def motor_test_settings(config: LinkConfig) -> LinkConfig:
    """100% speed is MOTOR_TOP_BYTE, and the power goes up evenly from zero."""
    return replace(config, motor_start_byte=NO_THROTTLE, full_speed_byte=MOTOR_TOP_BYTE,
                   max_speed_pct=100.0)


def find_motor_start(link: CarLink, stream: CameraStream, ask: Callable[[str], str]) -> str:
    """Raise the power step by step. The link must have motor_test_settings()."""
    ask("Hold the car with all wheels in the air, then press Enter.")
    for byte in range(NO_THROTTLE + MOTOR_STEP, MOTOR_TOP_BYTE + 1, MOTOR_STEP):
        print(f"Power {byte}...")
        hold(link, WHEEL_STRAIGHT, 100 * (byte - NO_THROTTLE) / (MOTOR_TOP_BYTE - NO_THROTTLE), 1.0)
        link.stop()
        if wait_for_new_picture(stream) is None:
            return (f"The connection was lost at power {byte}. If this repeats with a full battery "
                    "and the car close by, the motor is pulling the car's power down.")
        answer = ask_one_of(ask, "Rear wheels: [f]orward, [b]ackward or [n]ot at all?",
                            ("f", "b", "n"))
        if answer == "f":
            if byte <= ENOUGH_START_BYTE:
                return f"The motor works, forward, from power {byte}. Nothing to change."
            return (f"The motor starts only at {byte}. Set motor_start_byte: {byte} and "
                    f"full_speed_byte: {byte + START_TO_FULL} in configs/real.yaml.")
        if answer == "b":
            start = 2 * NO_THROTTLE - max(byte, ENOUGH_START_BYTE)
            return (f"The motor runs backward at {byte}. Set motor_start_byte: {start} and "
                    f"full_speed_byte: {start - START_TO_FULL} in configs/real.yaml.")
    return ("The motor never moved, but the connection held. Check that the car drives with its "
            "own phone app.")


def ask_one_of(ask: Callable[[str], str], question: str, answers: tuple[str, ...]) -> str:
    while (answer := ask(question + " ").strip().lower()[:1]) not in answers:
        pass
    return answer


def wait_for_new_picture(stream: CameraStream) -> float | None:
    """Seconds until a picture taken from now on arrives, or None if the video is gone."""
    start_s = time.perf_counter()
    try:
        while True:
            time_s, _ = stream.read(max(0.0, start_s + LOST_S - time.perf_counter()))
            if time_s > start_s:
                return time_s - start_s
    except VideoLostError:
        return None


def measure_latency(link: CarLink, stream: CameraStream, speed: float) -> list[float]:
    """Seconds from sending "go" to the first picture that moves, for several short pushes."""
    results = []
    for _ in range(PULSES):
        still, _ = watch_motion(link, stream, 0.0, REST_S)
        # The first part of the rest may still show the car rolling.
        noise = [change for _, change in still[len(still) // 2:]] or [0.0]
        moving, start_s = watch_motion(link, stream, speed, PULSE_S)
        after, _ = watch_motion(link, stream, 0.0, 0.5)
        limit = max(noise) + max(MIN_MOTION, max(noise) - median(noise))
        first = next((t for t, change in moving + after if change > limit), None)
        if first is not None:
            results.append(first - start_s)
    return results


def watch_motion(link: CarLink, stream: CameraStream, speed: float,
                 seconds: float) -> tuple[list[tuple[float, float]], float]:
    """Hold a speed. Returns (time, how much the picture changed) per frame, and the start time."""
    previous = small_floor(stream.read()[1])
    start_s = time.perf_counter()
    link.send(WHEEL_STRAIGHT, speed)
    changes = []
    while time.perf_counter() < start_s + seconds:
        time_s, frame = stream.read()
        link.send(WHEEL_STRAIGHT, speed)
        current = small_floor(frame)
        changes.append((time_s, float(cv2.absdiff(current, previous).mean())))
        previous = current
    return changes, start_s


def first_frame(stream: CameraStream) -> np.ndarray | None:
    print("Waiting for video...")
    try:
        return stream.read(FIRST_FRAME_S)[1]
    except VideoLostError:
        return None


@contextmanager
def connect(config: LinkConfig, open_capture: Callable[[], Capture]
            ) -> Iterator[tuple[CarLink, CameraStream]]:
    # The link closes first: the car must be stopped before anything slower is cleaned up.
    with CameraStream(open_capture, config.fps, config.video_timeout_s) as stream, \
            CarLink(config) as link:
        yield link, stream


def make_fake(config: LinkConfig,
              track: str = "tracks/pink_1.yaml") -> tuple[LinkConfig, FakeCar]:
    sim = load_config(SIM_CONFIG)
    k = sim.camera
    camera = replace(k, width_px=k.width_px // 2, height_px=k.height_px // 2, fx_px=k.fx_px / 2,
                     fy_px=k.fy_px / 2, cx_px=k.cx_px / 2, cy_px=k.cy_px / 2)
    local = replace(config, ip="127.0.0.1", port=0)
    fake = FakeCar(Simulator(replace(sim, camera=camera), load_track(track)), local)
    return replace(local, port=fake.address[1]), fake


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("check", "motor", "drive", "latency"))
    parser.add_argument("--camera", action="store_true", help="with drive: by camera only")
    parser.add_argument("--race", action="store_true",
                        help="with drive: by camera, following the borders of the road")
    parser.add_argument("--speed", type=float, default=30.0, help="speed %%")
    parser.add_argument("--fake", action="store_true", help="use a simulated car")
    args = parser.parse_args()
    by_camera = args.camera or args.race
    config = load_link_config(LINK_CONFIG)
    if not 0 < args.speed <= config.max_speed_pct:
        parser.error(f"--speed must be above 0 and at most {config.max_speed_pct:.0f} "
                     f"(max_speed_pct in {LINK_CONFIG})")
    sim = load_config(SIM_CONFIG)
    if args.fake:
        config, fake = make_fake(config)
        sim = fake.sim.config
        open_capture: Callable[[], Capture] = lambda: fake
    else:
        sim = as_real_car(sim, LINK_CONFIG)

        def open_capture() -> Capture:
            return open_car_video(config)

    def make_driver() -> LaneDriver:
        return build_driver("race" if args.race else "lane", sim, args.speed, HeldButtons())

    if args.what == "motor":
        config = motor_test_settings(config)

    with nullcontext() if args.fake else only_program(), \
            connect(config, open_capture) as (link, stream):
        if args.what == "check":
            problems = check(link, stream, input, Path("runs/car_check.jpg"), config)
            print("\nEverything works." if not problems else "\nTo fix:")
            for problem in dict.fromkeys(problems):
                print(f"- {problem}")
            return
        if first_frame(stream) is None:
            raise SystemExit(why_no_video(config))
        if args.what == "motor":
            print(find_motor_start(link, stream, input))
            return
        if args.what == "latency":
            report_latency(measure_latency(link, stream, args.speed))
            return
        configs = settings_files((SIM_CONFIG, LINK_CONFIG, DRIVER_CONFIG, RACE_CONFIG, RECOVERY_CONFIG))
        print(which_car(sim.car, config))
        with RunRecorder(new_run_folder(), config.fps, configs) as recorder:
            cuts = drive(stream, link, LiveWindow("Car"), recorder,
                         make_driver if by_camera else None, config.video_timeout_s, config.resume_s)
            link.stop()
        print(f"saved {recorder.folder}")
        print(f"video: {len(cuts)} times cut or broken while driving, "
              f"longest {max(cuts, default=0):.1f} s, "
              f"{sum(cut >= config.video_timeout_s for cut in cuts)} of them stopped the car")
        if recorder.dropped:
            print(f"{recorder.dropped} frames were not saved: the disk was too slow")
        if recorder.error:
            print(f"recording failed: {recorder.error}")


def which_car(car: CarConfig, link: LinkConfig) -> str:
    measured = Path(LINK_CONFIG).with_name(MY_CAR).exists()
    source = "measured by tools.calibrate" if measured else f"from {LINK_CONFIG}"
    return (f"This car: {car.max_speed_cm_s:.0f} cm/s at 100%, wheels {car.max_steer_left_deg:.0f} degrees "
            f"to the left and {car.max_steer_right_deg:.0f} to the right, straight at byte "
            f"{link.steer_center_byte} ({source})")


def report_latency(delays_s: list[float]) -> None:
    if len(delays_s) < 3:
        raise SystemExit("The picture hardly moved. Put the car on the sheet, or raise --speed.")
    print("Delays (ms): " + ", ".join(f"{d * 1000:.0f}" for d in delays_s))
    print(f"Set command_latency_s: {median(delays_s):.2f} in {LINK_CONFIG}")


if __name__ == "__main__":
    try:
        main()
    except CarBusyError as problem:
        raise SystemExit(problem) from None
