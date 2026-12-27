from dataclasses import replace

import numpy as np
import pytest

from src.sim.track import InvalidTrackError, load_track, random_variation


def test_center_line_is_closed_and_evenly_spaced(track):
    gaps = np.linalg.norm(np.roll(track.centerline, -1, axis=0) - track.centerline, axis=1)
    assert gaps.max() < 0.3
    assert gaps.min() > 0.2


def test_center_line_passes_through_every_waypoint(track):
    for point in track.waypoints_cm:
        assert np.linalg.norm(track.centerline - point, axis=1).min() < 0.2


def test_same_seed_gives_same_picture(track):
    assert np.array_equal(track.render(5), track.render(5))


def test_dash_gaps_are_uneven_but_within_range(track):
    dashes = track.dashes()
    gaps = [np.linalg.norm(b[0] - a[-1]) for a, b in zip(dashes, dashes[1:])]
    assert np.ptp(gaps) > 0.5
    assert min(gaps) > track.dash_gap_cm[0] - 0.4
    assert max(gaps) < track.dash_gap_cm[1] + 0.4


def test_track_leaving_the_sheet_is_rejected(track):
    with pytest.raises(InvalidTrackError, match="leaves the sheet"):
        replace(track, size_cm=(60, 100)).validate()


def test_lanes_that_touch_are_rejected(track):
    wide = replace(track, lane_width_cm=22, size_cm=(90, 120),
                   waypoints_cm=tuple((x + 10, y + 10) for x, y in track.waypoints_cm))
    with pytest.raises(InvalidTrackError, match="touch"):
        wide.validate()


def test_unknown_theme_is_rejected(track):
    with pytest.raises(ValueError, match="theme"):
        replace(track, theme="blue")


@pytest.mark.parametrize("seed", range(6))
def test_variations_are_valid_and_repeatable(track, seed):
    variation = random_variation(track, seed)
    variation.validate()
    assert variation == random_variation(track, seed)


def test_variations_differ(track):
    made = [random_variation(track, seed) for seed in range(8)]
    assert {t.theme for t in made} == {"pink", "white"}
    assert len({t.lane_width_cm for t in made}) == 8


def test_track_file_with_missing_keys_is_rejected(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text("name: x\ntheme: pink\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing keys"):
        load_track(path)


def test_swapped_dash_range_is_rejected(track):
    with pytest.raises(ValueError, match="smallest"):
        replace(track, dash_gap_cm=(3, 1))


def test_track_with_drawn_borders(white_track):
    """The road is what lies between the two borders, however wide it is there."""
    white_track.validate()
    assert white_track.is_on_road(white_track.centerline).all()
    on_road = white_track.is_on_road(np.array(
        [[80, 8], [80, 20], [80, 3], [80, 0.5], [152, 45], [-5, 10], [80, 70]], float))
    assert on_road.tolist() == [True, False, True, False, True, False, False]
    dark = white_track.render(10).min(2) < 100
    for x, y in white_track.outer_cm[::9] + white_track.inner_cm[::9]:
        assert dark[round(y * 10) - 2:round(y * 10) + 3, round(x * 10) - 2:round(x * 10) + 3].any()


def test_drawn_borders_turn_around_with_the_track(white_track):
    back = white_track.reversed()
    back.validate()
    assert np.array_equal(back.lane_mask(5), white_track.lane_mask(5))


def test_one_border_is_not_a_road(white_track):
    with pytest.raises(ValueError, match="both borders"):
        replace(white_track, inner_cm=())
