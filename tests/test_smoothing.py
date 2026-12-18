"""Tests for YOUR smoothing implementation (ambient/smoothing.py).

These fail until `smooth` is implemented. That's expected: make them pass.
"""
import numpy as np

from ambient.smoothing import smooth


def frame(value):
    return np.full((9, 16, 3), value, dtype=np.float32)


def test_first_frame_is_returned_as_is():
    out = smooth(None, frame(100), 0.6)
    np.testing.assert_allclose(out, frame(100))


def test_amount_zero_means_no_smoothing():
    np.testing.assert_allclose(smooth(frame(0), frame(200), 0.0), frame(200))


def test_blends_by_amount():
    # Keep 60% of the old frame (100) and take 40% of the new one (104).
    np.testing.assert_allclose(smooth(frame(100), frame(104), 0.6), frame(101.6), atol=0.05)

def test_big_change_reacts_faster():
    # Keep 60% of the old frame (0) and take 40% of the new one (255).
    # But the frames differ a lot, so we should react faster than that.
    np.testing.assert_allclose(smooth(frame(0), frame(255), 0.6), frame(255), atol=1e-4)

def test_converges_to_a_still_image():
    out = frame(0)
    for _ in range(50):
        out = smooth(out, frame(255), 0.6)
    np.testing.assert_allclose(out, frame(255), atol=0.5)


def test_does_not_modify_inputs():
    prev, cur = frame(0), frame(200)
    smooth(prev, cur, 0.6)
    np.testing.assert_allclose(prev, frame(0))
    np.testing.assert_allclose(cur, frame(200))
