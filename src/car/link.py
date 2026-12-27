"""Sends wheel and speed commands to the real car over UDP."""
from __future__ import annotations

import math
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml

from src.car.start_power import StartPower
from src.core.config import build_section
from src.core.types import WHEEL_STRAIGHT

# Format from the course starter code: byte 9 steering, 10 throttle, 14 = XOR of bytes 9-11.
PACKET = bytes.fromhex("ca 47 d5 00 00 00 00 00 66 80 80 80 00 00 80 99")
STEER, THROTTLE, EXTRA, CHECKSUM = 9, 10, 11, 14
NO_THROTTLE = 128
ONLY_PROGRAM_PORT = 23460  # on this computer only. Taken while a program drives the car
CLOSING_S = 0.5  # repeat the stop this long before disconnecting


@dataclass(frozen=True)
class LinkConfig:
    ip: str
    port: int
    video_url: str
    video_transport: str
    fps: float
    send_hz: float
    watchdog_s: float
    video_timeout_s: float
    resume_s: float
    steer_left_byte: int
    steer_center_byte: int
    steer_right_byte: int
    motor_start_byte: int
    full_speed_byte: int
    max_speed_pct: float
    max_reverse_pct: float

    def __post_init__(self) -> None:
        if min(self.fps, self.send_hz, self.watchdog_s, self.video_timeout_s) <= 0:
            raise ValueError("link rates and timeouts must be positive")
        if self.resume_s < 0:
            raise ValueError("link.resume_s cannot be negative")
        if self.video_transport not in ("tcp", "udp"):
            raise ValueError("link.video_transport must be tcp or udp")
        for name in ("steer_left_byte", "steer_center_byte", "steer_right_byte",
                     "motor_start_byte", "full_speed_byte"):
            value = getattr(self, name)
            if not isinstance(value, int) or not 0 <= value <= 255:
                raise ValueError(f"link.{name} must be a whole number from 0 to 255")
        low, high = sorted((self.steer_left_byte, self.steer_right_byte))
        if not low < self.steer_center_byte < high:
            raise ValueError("link.steer_center_byte must be between the left and right bytes")
        start, full = self.motor_start_byte - NO_THROTTLE, self.full_speed_byte - NO_THROTTLE
        if start * full < 0 or abs(start) >= abs(full):
            raise ValueError("link.motor_start_byte must be between 128 and full_speed_byte")
        if not 0 <= self.max_speed_pct <= 100:
            raise ValueError("link.max_speed_pct must be between 0 and 100")
        if not 0 <= self.max_reverse_pct <= 100:
            raise ValueError("link.max_reverse_pct must be between 0 and 100")


def load_link_config(path: str | Path) -> LinkConfig:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return build_section(LinkConfig, "link", raw.get("link"))


def throttle_byte(config: LinkConfig, speed_pct: float, extra: int = 0) -> int:
    """Less than motor_start_byte does not move the car, so already 1% begins there.

    extra moves that beginning up. It never makes the car faster than full_speed_byte.
    """
    if speed_pct == 0:
        return NO_THROTTLE
    full = config.full_speed_byte - NO_THROTTLE
    start = config.motor_start_byte - NO_THROTTLE
    start += math.copysign(min(extra, abs(full - start)), full)
    power = start + abs(speed_pct) / 100 * (full - start)
    return round(NO_THROTTLE + (power if speed_pct > 0 else -power))


def build_packet(config: LinkConfig, wheel_pct: float, speed_pct: float,
                 extra: int = 0) -> bytes:
    share = (wheel_pct - WHEEL_STRAIGHT) / WHEEL_STRAIGHT
    end = config.steer_right_byte if share > 0 else config.steer_left_byte
    packet = bytearray(PACKET)
    packet[STEER] = round(config.steer_center_byte + abs(share) * (end - config.steer_center_byte))
    packet[THROTTLE] = throttle_byte(config, speed_pct, extra)
    packet[CHECKSUM] = packet[STEER] ^ packet[THROTTLE] ^ packet[EXTRA]
    return bytes(packet)


class CarBusyError(RuntimeError):
    """Another program on this computer is still connected to the car."""


@contextmanager
def only_program() -> Iterator[None]:
    """Two programs at once fight over the car: the one that waits keeps telling it to stop."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as mark:
        try:
            mark.bind(("127.0.0.1", ONLY_PROGRAM_PORT))
        except OSError:
            raise CarBusyError("Another program is still connected to the car, and it keeps telling "
                               "it to stop. Close it: Ctrl+C in its window, or close all the black "
                               "windows and open one again.") from None
        yield


class CarLink:
    """Repeats the latest command from its own thread, so one lost packet does not matter.

    If send() is not called for watchdog_s, it sends "stop" instead. Use it with `with`:
    leaving the block always stops the car.
    """

    def __init__(self, config: LinkConfig) -> None:
        self._config = config
        self._lock = threading.Lock()
        self._command = (WHEEL_STRAIGHT, 0.0)
        self._command_s = -math.inf
        self._silent = False
        self._start = StartPower()
        self._closing = threading.Event()
        self.error: str | None = None
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._thread = threading.Thread(target=self._repeat, name="car-link", daemon=True)
        self._thread.start()

    def __enter__(self) -> CarLink:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def send(self, wheel_pct: float, speed_pct: float) -> None:
        if not (math.isfinite(wheel_pct) and math.isfinite(speed_pct)):
            raise ValueError("wheel and speed must be finite numbers")
        wheel = min(100.0, max(0.0, wheel_pct))
        with self._lock:
            self._command = wheel, self.limit_speed(speed_pct)
            self._command_s = time.perf_counter()
            self._transmit(*self._command)

    def watch(self, time_s: float, frame: np.ndarray) -> None:
        """Give it every new picture. If the car should drive but stands still, it gets more power."""
        with self._lock:
            self._start.see(time_s, frame, self._command[1])

    def limit_speed(self, speed_pct: float) -> float:
        """Negative is backward, which has its own limit."""
        return min(self._config.max_speed_pct, max(-self._config.max_reverse_pct, speed_pct))

    def stop(self) -> None:
        self.send(WHEEL_STRAIGHT, 0.0)

    def go_silent(self, silent: bool) -> None:
        """Send nothing at all, to check that the car stops by itself when it loses us."""
        with self._lock:
            self._silent = silent

    def close(self) -> None:
        if self._closing.is_set():
            return
        self.go_silent(False)
        self.stop()
        try:
            time.sleep(CLOSING_S)  # the thread keeps repeating the stop, even after Ctrl+C here
        finally:
            self._closing.set()
            self._thread.join()
            self._socket.close()

    def _repeat(self) -> None:
        while not self._closing.wait(1 / self._config.send_hz):
            with self._lock:
                wheel, speed = self._command
                if time.perf_counter() - self._command_s > self._config.watchdog_s:
                    speed = 0.0
                self._transmit(wheel, speed)

    def _transmit(self, wheel: float, speed: float) -> None:
        if self._silent:
            return
        try:
            self._socket.sendto(build_packet(self._config, wheel, speed, self._start.extra),
                                (self._config.ip, self._config.port))
            self.error = None
        except OSError as problem:  # Wi-Fi dropped: keep trying, the window shows the error
            self.error = str(problem)
