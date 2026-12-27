"""The goal of the race, on the simulator: five laps in a minute without leaving the lane."""
import csv
from dataclasses import replace

import pytest

from src.sim.track import load_track
from tests.conftest import ROOT
from tools.race_benchmark import believed_config, half_resolution
from tools.sim_race import our_car, race


@pytest.mark.parametrize("backwards", [False, True])
def test_five_laps_in_a_minute(track, backwards):
    """A 20 cm turning circle and the driver with recovery, as on the car.

    Half resolution, to be quick, so the road is seen less exactly. That is why the limit is 70%:
    at 60% and 80% one direction touches the line for a moment. At full resolution all are clean,
    see docs/benchmark/race.md.
    """
    result = race(believed_config(20, 20), track.reversed() if backwards else track, 70, 60)
    assert result.laps >= 5
    assert len(result.lap_times) >= 5
    assert result.lane_exits == 0
    assert result.backed_up == 0


@pytest.mark.parametrize("backwards", [False, True])
def test_our_white_board(white_track, backwards):
    """The road is wider in the bends. On 27.12 the real car stopped there and backed off the board."""
    result = race(believed_config(23, 23), white_track.reversed() if backwards else white_track,
                  50, 20)
    assert result.laps > 1.1
    assert result.lane_exits == 0
    assert result.backed_up == 0


@pytest.mark.parametrize("sheet", ["white_1", "pink_2"])
def test_our_own_car_on_both_of_our_boards(config, sheet):
    """The camera, turning circles, delay and speed that we measured in the drives of 27.12.

    With the camera angle we had guessed before, the car stopped here for no reason on both boards,
    and backed up on the pink one. The real car did the same.
    """
    config = our_car(replace(config, camera=half_resolution(config.camera)))
    result = race(config, load_track(ROOT / "tracks" / f"{sheet}.yaml"), 40, 25)
    assert result.laps > 1.7                         # it drives 26 cm/s at 40%
    assert result.lane_exits == 0
    assert result.backed_up == 0


def test_a_race_is_saved_in_the_files_of_the_assignment(track, tmp_path):
    folder = tmp_path / "race"
    race(believed_config(20, 20), track, 80, 1.0, folder)
    rows = list(csv.reader(open(folder / "commands.csv")))
    assert rows[0] == ["time", "frame", "wheel", "speed"]
    assert len(rows) == 1 + 25                       # one for each picture
    assert (folder / "raw.mp4").stat().st_size and (folder / "overlay.mp4").stat().st_size
