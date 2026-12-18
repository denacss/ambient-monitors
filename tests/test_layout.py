import numpy as np
import pytest

from ambient.layout import Rect, build_sample_map, classify_side, gap_between

MAIN = Rect(0, 0, 1920, 1080)


@pytest.mark.parametrize(
    "other, expected",
    [
        (Rect(1920, 0, 1920, 1080), "right"),
        (Rect(-1920, 0, 1920, 1080), "left"),
        (Rect(0, -1080, 1920, 1080), "top"),
        (Rect(0, 1080, 1920, 1080), "bottom"),
        (Rect(1920, 300, 1080, 1920), "right"),  # portrait monitor, lower down
        (Rect(2000, -2000, 1920, 1080), "top"),  # diagonal: further up than right
        (Rect(0, 0, 1920, 1080), None),  # duplicated display
    ],
)
def test_classify_side(other, expected):
    assert classify_side(MAIN, other) == expected


def test_gap_between():
    assert gap_between(MAIN, Rect(2020, 0, 1920, 1080), "right") == 100
    assert gap_between(MAIN, Rect(1920, 0, 1920, 1080), "right") == 0


def test_right_monitor_samples_mirrored_right_strip():
    m = build_sample_map(MAIN, Rect(1920, 0, 1920, 1080), "right", out_w=10, out_h=6, strip_depth=0.25, mode="mirror")
    assert m.u.shape == (6, 10)
    # Next to the main monitor we sample its right edge; further out we move inwards.
    assert m.u[0, 0] > 0.98
    assert m.u[0, -1] == pytest.approx(0.75, abs=0.02)
    assert np.all(np.diff(m.u[0]) < 0)
    # Same vertical extent, so rows map straight across.
    np.testing.assert_allclose(m.v[:, 0], (np.arange(6) + 0.5) / 6, atol=1e-6)
    # Distance grows away from the main monitor.
    assert np.all(np.diff(m.distance[0]) > 0)


def test_left_monitor_is_mirror_of_right():
    left = build_sample_map(MAIN, Rect(-1920, 0, 1920, 1080), "left", 10, 6, 0.25, mode="mirror")
    right = build_sample_map(MAIN, Rect(1920, 0, 1920, 1080), "right", 10, 6, 0.25, mode="mirror")
    np.testing.assert_allclose(left.u, 1 - right.u[:, ::-1], atol=1e-6)
    np.testing.assert_allclose(left.distance, right.distance[:, ::-1], atol=1e-6)


def test_offset_monitor_clamps_to_main_edges():
    # Right monitor shifted down by half its height: its bottom half is below the main screen.
    m = build_sample_map(MAIN, Rect(1920, 540, 1920, 1080), "right", 4, 8, 0.25)
    assert m.v[0, 0] > 0.5
    assert m.v[-1, 0] == 1.0


def test_top_monitor_samples_top_strip():
    m = build_sample_map(MAIN, Rect(0, -1080, 1920, 1080), "top", 8, 10, 0.3, mode="mirror")
    assert m.v[-1, 0] < 0.02  # bottom row of the top monitor is next to the main's top edge
    assert m.v[0, 0] == pytest.approx(0.3, abs=0.02)
    assert np.all(np.diff(m.distance[:, 0]) < 0)


def test_extend_mode_samples_edge_band_centre_everywhere():
    m = build_sample_map(MAIN, Rect(1920, 0, 1920, 1080), "right", 10, 6, 0.1)
    np.testing.assert_allclose(m.u, 0.95, atol=1e-6)  # middle of the outer 10%
    left = build_sample_map(MAIN, Rect(-1920, 0, 1920, 1080), "left", 10, 6, 0.1)
    np.testing.assert_allclose(left.u, 0.05, atol=1e-6)
    top = build_sample_map(MAIN, Rect(0, -1080, 1920, 1080), "top", 8, 10, 0.1)
    np.testing.assert_allclose(top.v, 0.05, atol=1e-6)


def test_unknown_mode_rejected():
    with pytest.raises(ValueError):
        build_sample_map(MAIN, Rect(1920, 0, 1920, 1080), "right", 4, 4, 0.1, mode="sideways")
