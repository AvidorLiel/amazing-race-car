"""Contracts between seeing the road, planning the speed, driving, and the dashboard.

Floor points are (forward, right) in cm from the middle of the rear axle, nearest first.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


def no_points() -> np.ndarray:
    return np.empty((0, 2))


@dataclass(frozen=True)
class Road:
    """The road region the car is on, or the one beside it if the car is on none, seen in one frame."""

    mask: np.ndarray                                             # yes/no, bird's-eye view
    center: np.ndarray = field(default_factory=no_points)        # middle of the region
    left: np.ndarray = field(default_factory=no_points)          # seen black edge, left side
    right: np.ndarray = field(default_factory=no_points)         # seen black edge, right side
    confidence: float = 0.0                                      # 0-1
    beside: bool = False                                         # a border lies between it and the car

    @property
    def found(self) -> bool:
        return len(self.center) >= 2


@dataclass(frozen=True)
class SpeedPlan:
    """How fast to be at each point of the road ahead."""

    path: np.ndarray = field(default_factory=no_points)
    speed_cm_s: np.ndarray = field(default_factory=lambda: np.empty(0))
    time_s: np.ndarray = field(default_factory=lambda: np.empty(0))  # arrival at each point
    target_pct: float = 0.0                                          # speed command to send now
    action: str = "stop"                                             # accelerate, hold, brake, stop
