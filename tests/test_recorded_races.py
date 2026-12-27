"""The recorded races that we hand in are complete, and their files fit together."""
import csv

import cv2
import pytest

from tests.conftest import ROOT

RACES = sorted((ROOT / "docs/races").iterdir())


def seconds(video):
    capture = cv2.VideoCapture(str(video))
    return capture.get(cv2.CAP_PROP_FRAME_COUNT) / capture.get(cv2.CAP_PROP_FPS)


def rows(path):
    with open(path, encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


@pytest.mark.parametrize("race", RACES, ids=lambda race: race.name)
def test_every_picture_of_a_race_has_a_row(race):
    commands, seen = rows(race / "commands.csv"), rows(race / "telemetry.csv")
    assert list(commands[0]) == ["time", "frame", "wheel", "speed"]
    assert [int(row["frame"]) for row in commands] == list(range(len(commands)))
    times = [float(row["time"]) for row in commands]
    assert times == sorted(times) and times == [float(row["time"]) for row in seen]
    assert all(0 <= float(row["wheel"]) <= 100 for row in commands)
    assert all(-100 <= float(row["speed"]) <= 100 for row in commands)
    assert (race / "README.md").exists() and list(race.glob("overlay*.mp4"))


def test_the_original_video_and_the_one_with_the_drawing_show_the_same_time():
    pairs = [(raw, raw.with_name(raw.name.replace("raw", "overlay")))
             for race in RACES for raw in race.glob("raw*.mp4")]
    assert any(raw.parent.name.startswith("real-car") for raw, _ in pairs)
    for raw, overlay in pairs:
        raw_s, overlay_s = seconds(raw), seconds(overlay)
        assert raw_s > 50 and raw_s == pytest.approx(overlay_s, abs=0.1)
