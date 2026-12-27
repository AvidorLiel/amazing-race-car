"""Builds the driver chosen on the page. Holding the buttons is a driver too."""
from __future__ import annotations

import time
from collections.abc import Callable

from src.control.lane_driver import LaneDriver, load_driver_config, with_speed
from src.control.recovery import SafeLaneDriver, SafeRaceDriver, load_recovery_config
from src.core.config import SimConfig
from src.core.types import WHEEL_STRAIGHT
from src.planning.speed_profile import load_race_config

DRIVER_CONFIG, RACE_CONFIG = "configs/driver.yaml", "configs/race.yaml"
RECOVERY_CONFIG = "configs/recovery.yaml"
MODES = ("race", "lane", "manual")
HOLD_S = 0.5  # the page repeats a held button faster than this, or it counts as released


class HeldButtons:
    def __init__(self, clock: Callable[[], float] = time.perf_counter) -> None:
        self._clock = clock
        self.release()

    def press(self, wheel: float, gas: bool) -> None:
        self._held = (self._clock(), wheel, gas)

    def release(self) -> None:
        self._held = (float("-inf"), WHEEL_STRAIGHT, False)

    def current(self) -> tuple[float, bool]:
        pressed_s, wheel, gas = self._held
        if self._clock() - pressed_s > HOLD_S:
            return WHEEL_STRAIGHT, False
        return wheel, gas


class ManualDriver(LaneDriver):
    """Looks at the road like LaneDriver, for the picture, but does what the buttons say."""

    def __init__(self, *args: object, held: HeldButtons, speed_pct: float) -> None:
        super().__init__(*args)
        self._held, self._speed_pct = held, speed_pct

    def _steer(self, time_s: float) -> tuple[float, float]:
        self.mode = "manual"
        wheel, gas = self._held.current()
        return wheel, self._speed_pct if gas else 0.0


def build_driver(mode: str, sim: SimConfig, limit_pct: float, held: HeldButtons) -> LaneDriver:
    settings = with_speed(load_driver_config(DRIVER_CONFIG), limit_pct, sim.car)
    if mode == "manual":
        return ManualDriver(settings, sim.car, sim.camera, held=held, speed_pct=limit_pct)
    recovery = load_recovery_config(RECOVERY_CONFIG)
    if mode == "race":
        return SafeRaceDriver(settings, sim.car, sim.camera, load_race_config(RACE_CONFIG),
                              recovery=recovery)
    return SafeLaneDriver(settings, sim.car, sim.camera, recovery=recovery)
