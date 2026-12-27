"""The simulated board and the saved drives on the page."""
import re

import cv2
import numpy as np
import pytest

from src.car.link import load_link_config
from src.sim.track import load_track
from src.web.board import TRACKS, Board
from src.web.player import Player
from src.web.runs import FLOOR_ONLY, find_run_file, list_runs
from src.web.session import RACES, open_rig
from tests.conftest import ROOT
from tools.car import make_fake

PAGE = (ROOT / "src/web/static/page.html").read_text(encoding="utf-8")
TIMES = [0.0, 0.1, 0.2, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6]  # the video stood still for 0.8 s


def save_video(path, pictures, fps=20):
    """Every picture has its own brightness, so a test can tell which one it got."""
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (64, 48))
    for k in range(pictures):
        writer.write(np.full((48, 64, 3), min(250, 10 + 20 * k), np.uint8))
    writer.release()


def save_times(folder, times):
    rows = [f"{t:.3f},{k},50,40" for k, t in enumerate(times)]
    (folder / "commands.csv").write_text("\n".join(["time,frame,wheel,speed", *rows]) + "\n")


def which(jpeg):
    picture = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_GRAYSCALE)
    return round((float(picture.mean()) - 10) / 20)


# Saved drives

@pytest.fixture
def drive(tmp_path):
    folder = tmp_path / "runs" / "20260101-120000-000"
    save_video(folder / "overlay.mp4", len(TIMES))
    save_times(folder, TIMES)
    return folder


def test_a_saved_drive_plays_with_its_true_times(drive):
    player = Player()
    asked = [0.0, 0.05, 0.15, 0.7, 1.0, 1.55, 99.0]
    assert [which(player.picture(drive / "overlay.mp4", at)) for at in asked] \
        == [0, 0, 1, 2, 3, 8, 9]
    player.close()


def test_the_slider_may_go_back(drive):
    player = Player()
    asked = [1.6, 0.0, 1.3, 1.2, 0.1, 0.1]
    assert [which(player.picture(drive / "overlay.mp4", at)) for at in asked] == [9, 0, 6, 5, 1, 1]
    player.close()


def test_a_video_without_a_matching_table_plays_at_its_own_speed(drive):
    save_times(drive, TIMES[:-1])  # one row is missing, so nobody knows which row is which picture
    player = Player()
    assert [which(player.picture(drive / "overlay.mp4", at)) for at in (0.0, 0.26, 0.46)] \
        == [0, 5, 9]
    player.close()


def test_two_drives_can_be_watched_in_turns(drive):
    other = drive.with_name("another")
    save_video(other / "overlay.mp4", 3)
    player = Player()
    assert which(player.picture(drive / "overlay.mp4", 1.6)) == 9
    assert which(player.picture(other / "overlay.mp4", 0.06)) == 1
    assert which(player.picture(drive / "overlay.mp4", 1.0)) == 3
    player.close()


def test_a_damaged_video_gives_no_picture(tmp_path):
    (tmp_path / "overlay.mp4").write_bytes(b"not a video")
    assert Player().picture(tmp_path / "overlay.mp4", 0.0) is None


# The recorded races of the project

def test_a_race_without_tables_is_listed_with_the_length_of_its_video(tmp_path):
    save_video(tmp_path / "real-car-9" / FLOOR_ONLY, 30)
    (tmp_path / "notes").mkdir()
    [race] = list_runs(tmp_path)
    assert race["name"] == "real-car-9" and race["seconds"] == pytest.approx(1.5)
    assert set(race["files"]) == {FLOOR_ONLY}
    assert find_run_file(tmp_path, "real-car-9", FLOOR_ONLY)


def test_every_race_of_the_project_has_a_title_on_the_page():
    races = list_runs(ROOT / RACES)
    assert {"real-car-1", "real-car-2", "real-car-3", "real-car-4"} <= {r["name"] for r in races}
    for race in races:
        shown = re.search(f'"{race["name"]}": \\[(\\d+), "[^"]*[א-ת]', PAGE)
        assert shown, race["name"]
        assert race["seconds"] > 50
        if race["name"].startswith("real"):  # the page must not promise more than the notes
            notes = " ".join((ROOT / RACES / race["name"] / "README.md").read_text("utf-8").split())
            assert f"{shown[1]} laps in a row" in notes


# The simulated board

@pytest.mark.parametrize("name", TRACKS)
def test_the_simulated_car_drives_on_the_chosen_board(name, monkeypatch):
    monkeypatch.chdir(ROOT)
    rig = open_rig("sim", name)
    try:
        assert rig.lap_cm == load_track(ROOT / f"tracks/{name}.yaml").length_cm
        height, width = rig.board().shape[:2]
        assert width > height  # lies on its side: that fits a phone better
        assert f'data-track="{name}"' in PAGE
    finally:
        rig.open_capture().release()


def test_every_board_of_the_project_can_be_chosen():
    assert set(TRACKS) == {file.stem for file in (ROOT / "tracks").glob("*.yaml")}


def test_the_board_shows_the_car_and_the_line_it_drove(monkeypatch):
    monkeypatch.chdir(ROOT)
    _, fake = make_fake(load_link_config(ROOT / "configs/real.yaml"))
    fake.release()
    board = Board(fake.sim)
    first = board.draw()
    assert board.draw().shape == first.shape and (board.draw() == first).all()
    for _ in range(40):
        fake.sim.send(50, 60)
        fake.sim.advance()
        last = board.draw()
    assert fake.sim.ground_truth().progress_cm > 10
    changed = (last != first).any(axis=2).mean()
    assert 0.001 < changed < 0.05  # the car and its line, and nothing else


def test_only_the_simulated_car_has_a_board(monkeypatch):
    monkeypatch.chdir(ROOT)
    assert open_rig("car").board is None
