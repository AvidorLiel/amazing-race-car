"""The recorded races that we hand in are complete, and their files fit together."""
import csv

import pytest

from tests.conftest import ROOT

RACES = sorted((ROOT / "docs/races").iterdir())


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
