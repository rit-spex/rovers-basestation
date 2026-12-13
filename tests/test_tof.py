"""ToF grid helpers: distance lookup and blue-to-red color scale."""

from basestation.panels.tof import (
    TOF_COUNT, TOF_MAX_INCHES, tof_color, tof_distance, tof_ready, tof_ratio)


def test_tof_scale_maps_zero_to_blue_and_max_to_red():
    blue = tof_color(0)
    red = tof_color(TOF_MAX_INCHES)
    assert int(blue[5:7], 16) > int(blue[1:3], 16)  # more blue than red
    assert int(red[1:3], 16) > int(red[5:7], 16)    # more red than blue


def test_tof_scale_clamps_outside_values():
    assert tof_ratio(-5) == 0.0
    assert tof_ratio(TOF_MAX_INCHES + 5) == 1.0
    assert tof_color(-5) == tof_color(0)
    assert tof_color(TOF_MAX_INCHES + 5) == tof_color(TOF_MAX_INCHES)


def test_tof_distance_accepts_canonical_and_alias_keys():
    assert tof_distance({"tof_1": 12.5}, 1) == 12.5
    assert tof_distance({"tof_distance_2": "3.25"}, 2) == 3.25
    assert tof_distance({"tof_3_in": 4}, 3) == 4.0


def test_tof_distance_accepts_a_list_bundle():
    values = [float(number) for number in range(1, TOF_COUNT + 1)]
    assert tof_distance({"tof": values}, 16) == 16.0
    assert tof_distance({"tof_values": values}, 4) == 4.0


def test_tof_ready_needs_at_least_one_distance():
    assert not tof_ready({})
    assert not tof_ready({"tof_1": None})
    assert tof_ready({"tof_16": 0})
