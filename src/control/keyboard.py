"""Keys for driving by hand: A/D steer, C center, W/S faster/slower, SPACE stop."""
from __future__ import annotations

from src.core.types import WHEEL_STRAIGHT

WHEEL_STEP, SPEED_STEP = 10.0, 5.0
# What the same key gives while the keyboard is in Hebrew.
HEBREW = {"ש": "a", "ד": "s", "ג": "d", "'": "w", "ב": "c", "ע": "g", "/": "q",
          "כ": "f", "נ": "b", "מ": "n", "ט": "y"}
HEBREW_CODES = {code: ord(english) for hebrew, english in HEBREW.items()
                for code in (ord(hebrew), hebrew.encode("cp1255")[0])}


def english(key: int) -> int:
    """The English letter of a key, whatever the keyboard language or Caps Lock."""
    if key in HEBREW_CODES:
        return HEBREW_CODES[key]
    key = key & 0xFF if key >= 0 else key
    key = HEBREW_CODES.get(key, key)
    return key + 32 if ord("A") <= key <= ord("Z") else key


def apply_key(key: int, wheel: float, speed: float) -> tuple[float, float]:
    changes = {ord("a"): (wheel - WHEEL_STEP, speed), ord("d"): (wheel + WHEEL_STEP, speed),
               ord("c"): (WHEEL_STRAIGHT, speed), ord("w"): (wheel, speed + SPEED_STEP),
               ord("s"): (wheel, speed - SPEED_STEP), ord(" "): (wheel, 0.0)}
    wheel, speed = changes.get(english(key), (wheel, speed))
    return min(100.0, max(0.0, wheel)), min(100.0, max(0.0, speed))
