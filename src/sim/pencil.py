"""The pencil sketch that is often still visible under the marker. On our own track it confused the car."""
from __future__ import annotations

import cv2
import numpy as np

from src.sim.track import Track

WOBBLE_CM, KNOTS_CM = 0.7, 5.0
STROKES = 60


def pencil_sketch(track: Track, px_per_cm: float, seed: int, darkness: float = 0.6,
                  width_cm: float = 0.05) -> np.ndarray:
    """The sheet seen from above, with a sketch: one line that joins the dashes, two more inside the lane,
    and strokes across it. As dark as the darkest pencil on our track, and a little thicker."""
    rng = np.random.default_rng(seed)
    marker = track.render(px_per_cm)
    sheet = marker.copy()
    pencil = tuple(int((1 - darkness) * level) for level in marker[2, 2])
    width = max(1, round(width_cm * px_per_cm))
    count = len(track.centerline)
    right = np.column_stack([-np.sin(track.headings), np.cos(track.headings)])
    for middle_cm in (0.0, -track.lane_width_cm / 4, track.lane_width_cm / 4):
        knots = rng.uniform(-WOBBLE_CM, WOBBLE_CM, round(track.length_cm / KNOTS_CM))
        wobble = np.interp(np.linspace(0, len(knots), count), np.arange(len(knots) + 1),
                           np.append(knots, knots[0]))
        line = track.centerline + (middle_cm + wobble)[:, None] * right
        cv2.polylines(sheet, [np.round(line * px_per_cm).astype(int)[:, None]], True, pencil, width)
    for i in rng.integers(0, count, STROKES):
        ends = track.centerline[[i, (i + rng.integers(-12, 13)) % count]]
        ends = ends + 0.4 * track.lane_width_cm * np.array([[1.0], [-1.0]]) * right[i]
        start, end = np.round(ends * px_per_cm).astype(int).tolist()
        cv2.line(sheet, start, end, pencil, width)
    drawn = marker.mean(2) < 0.5 * marker[2, 2].mean()      # the marker covers the pencil
    sheet[drawn] = marker[drawn]
    return sheet
