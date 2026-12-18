import numpy as np
import pytest

from ambient.config import Config, load_config
from ambient.layout import Rect, build_sample_map
from ambient.processing import SideRenderer, adjust_saturation, content_box, downscale, to_display

MAIN = Rect(0, 0, 1920, 1080)


def letterboxed(h=90, w=160, bar=12, colour=(40, 120, 200)):
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[bar:h - bar] = colour
    return img


def test_downscale_keeps_aspect_and_drops_alpha():
    frame = np.zeros((1080, 1920, 4), dtype=np.uint8)
    small = downscale(frame, 160)
    assert small.shape == (90, 160, 3)
    assert small.flags["C_CONTIGUOUS"]


def test_content_box_finds_letterbox():
    x0, y0, x1, y1 = content_box(letterboxed(bar=12))
    assert (x0, x1) == (0, 159)
    assert 12 <= y0 <= 14 and 75 <= y1 <= 77


def test_content_box_ignores_subtitles_in_bar():
    img = letterboxed(bar=12)
    img[80:84, 50:110] = 255  # subtitle text in the bottom bar
    _, y0, _, y1 = content_box(img)
    assert y1 < 78


def test_content_box_leaves_full_frame_alone():
    img = np.full((90, 160, 3), 100, dtype=np.uint8)
    assert content_box(img) == (0, 0, 159, 89)


def test_content_box_does_not_crop_dark_scene_with_one_bright_spot():
    img = np.zeros((90, 160, 3), dtype=np.uint8)
    img[40:50, 70:90] = 255
    assert content_box(img) == (0, 0, 159, 89)


def test_content_box_all_black_returns_full_frame():
    assert content_box(np.zeros((90, 160, 3), dtype=np.uint8)) == (0, 0, 159, 89)


def test_adjust_saturation():
    img = np.array([[[10.0, 100.0, 200.0]]], dtype=np.float32)
    grey = adjust_saturation(img, 0.0)
    assert np.allclose(grey, grey[..., :1])  # all channels equal
    assert adjust_saturation(img, 1.0) is img


def test_renderer_picks_up_edge_colour_and_fades():
    cfg = Config(brightness=1.0, saturation=1.0, falloff=1.5, blur=0)
    small = np.zeros((90, 160, 3), dtype=np.uint8)
    small[:, 140:] = (0, 0, 255)  # red on the right edge
    right = Rect(1920, 0, 1920, 1080)
    renderer = SideRenderer(build_sample_map(MAIN, right, "right", 16, 9, 0.1), cfg)
    out = renderer.render(small, (0, 0, 159, 89))
    assert out.shape == (9, 16, 3)
    assert out[4, 0, 2] > 200 and out[4, 0, 0] < 10  # red next to the main monitor
    assert out[4, -1, 2] < out[4, 0, 2]  # dimmer further away


def test_renderer_ignores_letterbox_bars_for_top_monitor():
    cfg = Config(brightness=1.0, falloff=0.0, blur=0, saturation=1.0)
    small = letterboxed(bar=12, colour=(0, 200, 0))
    top = Rect(0, -1080, 1920, 1080)
    renderer = SideRenderer(build_sample_map(MAIN, top, "top", 16, 9, 0.25), cfg)
    out = renderer.render(small, content_box(small))
    assert out[..., 1].min() > 150  # green everywhere, no black from the bar


def test_to_display_size_and_type():
    img = np.full((9, 16, 3), 300.0, dtype=np.float32)
    out = to_display(img, 1920, 1080)
    assert out.shape == (1080, 1920, 3) and out.dtype == np.uint8 and out.max() == 255


def test_config_rejects_unknown_keys(tmp_path):
    path = tmp_path / "c.json"
    path.write_text('{"brightnes": 0.5}')
    with pytest.raises(ValueError, match="brightnes"):
        load_config(path)


def test_config_validates_ranges(tmp_path):
    path = tmp_path / "c.json"
    path.write_text('{"smoothing": 1.0}')
    with pytest.raises(ValueError, match="smoothing"):
        load_config(path)


def test_extend_mode_has_no_horizontal_motion():
    """An object moving right on the main screen must not appear to move left on the right monitor.
    In extend mode each row of the side image is one colour (only dimmed by distance)."""
    cfg = Config(brightness=1.0, falloff=1.5, blur=0, saturation=1.0)
    right = Rect(1920, 0, 1920, 1080)
    renderer = SideRenderer(build_sample_map(MAIN, right, "right", 16, 9, 0.1), cfg)
    small = np.zeros((90, 160, 3), dtype=np.uint8)
    small[30:60, 150:156] = (255, 255, 255)  # bright object near the right edge
    out = renderer.render(small, (0, 0, 159, 89))
    # Divide out the distance falloff: what's left should be identical across each row.
    normalised = out / renderer.weight
    np.testing.assert_allclose(normalised, normalised[:, :1, :].repeat(16, axis=1), atol=1e-3)
    assert normalised[4, 0, 0] > 50  # the object's light shows up in the middle row
