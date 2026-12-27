"""Find out why the car's video gets cut. Hold the car with all wheels in the air.

    python -m tools.video_check            about one minute, on the car's Wi-Fi
    python -m tools.video_check --fake     try it without a car

It watches the video over TCP and over UDP, with the motor off and on, and counts the cuts. A picture
that lost a part on the way counts as missing: the car does not drive by it.
"""
from __future__ import annotations

import argparse
import time
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass, replace

from src.car.broken_picture import PictureCheck
from src.car.camera_stream import CameraStream, VideoLostError, open_car_video
from src.car.link import CarBusyError, CarLink, load_link_config, only_program
from src.core.types import WHEEL_STRAIGHT
from tools.car import FIRST_FRAME_S, LINK_CONFIG, make_fake

CUT_S = 0.3  # until this long the driving program goes on at full speed without a picture
POLL_S = 0.05
MOTOR_PCT = 30.0


@dataclass(frozen=True)
class Result:
    fps: float
    cuts: int
    longest_s: float
    stuck_s: float  # total length of the cuts


def summarize(times_s: list[float], start_s: float, end_s: float) -> Result:
    marks = [start_s, *times_s, end_s]
    gaps = [after - before for before, after in zip(marks, marks[1:])]
    cuts = [gap for gap in gaps if gap > CUT_S]
    return Result(len(times_s) / (end_s - start_s), len(cuts), max(gaps), sum(cuts))


def watch(stream: CameraStream, link: CarLink, speed: float, seconds: float,
          now: Callable[[], float] = time.monotonic) -> Result:
    """Note when each picture arrives. Keeps sending the speed while the video is stuck."""
    times: list[float] = []
    check = PictureCheck()
    start_s = current_s = now()
    while current_s < start_s + seconds:
        link.send(WHEEL_STRAIGHT, speed)
        try:
            time_s, picture = stream.read(POLL_S)
            if check.is_good(picture):
                times.append(time_s)
        except VideoLostError:
            pass
        current_s = now()
    return summarize([t for t in times if t >= start_s], start_s, current_s)


def advice(results: dict[tuple[str, bool], Result]) -> str:
    def badness(transport: str) -> float:
        return sum(results[transport, motor].stuck_s for motor in (False, True))

    best = min(("tcp", "udp"), key=badness)
    still, driving = results[best, False], results[best, True]
    text = f"Best: set video_transport: {best} in {LINK_CONFIG}.\n"
    if still.cuts == driving.cuts == 0:
        return text + "With it the video is good enough to drive."
    if still.cuts == 0:
        return text + ("The cuts start only when the motor runs, so the motor probably pulls the "
                       "power down. Charge the battery fully and test again.")
    return text + ("The video is cut even when the car stands still, so the motor is not the "
                   "reason. Suspect the Wi-Fi: move the computer within 1-2 m, close the phone "
                   "app, turn off other cars and hotspots nearby, and test again.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seconds", type=float, default=10.0, help="length of each part")
    parser.add_argument("--fake", action="store_true", help="use a simulated car")
    args = parser.parse_args()
    input("Hold the car with all wheels in the air, then press Enter. ")
    results = {}
    for transport in ("tcp", "udp"):
        config = replace(load_link_config(LINK_CONFIG), video_transport=transport)
        if args.fake:
            config, fake = make_fake(config)
        open_capture = (lambda: fake) if args.fake else (lambda: open_car_video(config))
        with nullcontext() if args.fake else only_program(), \
                CameraStream(open_capture, config.fps, config.video_timeout_s) as stream, \
                CarLink(config) as link:
            try:
                stream.read(FIRST_FRAME_S)
            except VideoLostError:
                print(f"{transport}: no video at all")
            for motor in (False, True):
                result = watch(stream, link, MOTOR_PCT if motor else 0.0, args.seconds)
                results[transport, motor] = result
                print(f"{transport}, motor {'on ' if motor else 'off'}: {result.fps:4.1f} good "
                      f"pictures a second, {result.cuts} cuts, longest {result.longest_s:.1f} s")
            link.stop()
    print("\n" + advice(results))


if __name__ == "__main__":
    try:
        main()
    except CarBusyError as problem:
        raise SystemExit(problem) from None
