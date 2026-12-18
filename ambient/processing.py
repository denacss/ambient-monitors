"""Per-frame image processing. Everything here works on tiny images (about 160x90),
which is why it stays cheap even in Python.
"""
from __future__ import annotations

import cv2
import numpy as np

from .config import Config
from .layout import SampleMap

# BGR luma weights (OpenCV images are BGR).
_LUMA = np.array([0.114, 0.587, 0.299], dtype=np.float32)

Box = tuple[int, int, int, int]  # x0, y0, x1, y1 (inclusive) in work-resolution pixels


def downscale(frame: np.ndarray, work_width: int) -> np.ndarray:
    """Shrink a captured frame to work resolution, keeping its aspect ratio.

    INTER_AREA averages all source pixels under each output pixel, so this is
    also the first (free) blur step and avoids flicker from fine detail.
    Accepts BGR or BGRA input and always returns contiguous BGR uint8.
    """
    h, w = frame.shape[:2]
    work_h = max(1, round(h * work_width / w))
    small = cv2.resize(frame, (work_width, work_h), interpolation=cv2.INTER_AREA)
    if small.ndim == 3 and small.shape[2] == 4:
        small = small[:, :, :3]
    return np.ascontiguousarray(small)


def _bars(is_content: np.ndarray) -> tuple[int, int] | None:
    """Length of the bar at each end of a 1-D content mask, or None if there is no content."""
    idx = np.flatnonzero(is_content)
    if idx.size == 0:
        return None
    return int(idx[0]), int(is_content.size - 1 - idx[-1])


def content_box(small: np.ndarray, threshold: float = 20.0, min_bar: float = 0.03) -> Box:
    """Find the picture inside letterbox (top/bottom) or pillarbox (left/right) bars.

    A row counts as "bar" when its *median* brightness is below `threshold`.
    The median (rather than the max or mean) ignores subtitles drawn in the
    bar, since text covers well under half of a row.

    Bars are only cropped when they're at least `min_bar` of the frame, roughly
    symmetric, and leave at least 40% of the frame. That stops a dark scene
    with one bright spot from being mistaken for a tiny letterboxed picture.
    """
    h, w = small.shape[:2]
    brightness = small.max(axis=2)  # brightest channel per pixel
    x0, y0, x1, y1 = 0, 0, w - 1, h - 1

    for axis, size in ((1, h), (0, w)):  # axis=1 -> rows (letterbox), axis=0 -> columns (pillarbox)
        bars = _bars(np.median(brightness, axis=axis) > threshold)
        if bars is None:
            continue
        start, end = bars
        big_enough = max(start, end) >= min_bar * size
        symmetric = abs(start - end) <= max(2, 0.05 * size)
        leaves_enough = size - start - end >= 0.4 * size
        if not (big_enough and symmetric and leaves_enough):
            continue
        # Step one pixel further in: the boundary pixel is a blend of picture and black after downscaling.
        lo, hi = start + 1, size - 1 - end - 1
        if hi <= lo:
            continue
        if axis == 1:
            y0, y1 = lo, hi
        else:
            x0, x1 = lo, hi
    return x0, y0, x1, y1


def adjust_saturation(img: np.ndarray, saturation: float) -> np.ndarray:
    """Push colours away from (or towards) grey. Works in float32, values may exceed 0..255."""
    if saturation == 1.0:
        return img
    grey = (img @ _LUMA)[..., None]
    return grey + saturation * (img - grey)


class SideRenderer:
    """Turns a work-resolution main-screen image into the ambient image for one side monitor."""

    def __init__(self, sample_map: SampleMap, cfg: Config):
        self.u = sample_map.u
        self.v = sample_map.v
        self.out_h, self.out_w = self.u.shape
        # Brightness and distance falloff never change, so they're folded into one precomputed weight map.
        self.weight = (cfg.brightness * np.exp(-cfg.falloff * sample_map.distance)).astype(np.float32)[..., None]
        self.blur = cfg.blur
        self.saturation = cfg.saturation
        self.extend = sample_map.mode == "extend"
        self.horizontal = sample_map.side in ("left", "right")
        self.strip_depth = sample_map.strip_depth

    def _band_average(self, small: np.ndarray, box: Box) -> np.ndarray:
        """Box-blur across the edge band (horizontally for left/right monitors, vertically
        for top/bottom), so sampling the band's centre gives the band's average colour."""
        x0, y0, x1, y1 = box
        if self.horizontal:
            k = max(1, round(self.strip_depth * (x1 - x0 + 1)))
            return cv2.blur(small, (k, 1))
        k = max(1, round(self.strip_depth * (y1 - y0 + 1)))
        return cv2.blur(small, (1, k))

    def render(self, small: np.ndarray, box: Box) -> np.ndarray:
        """Return the side monitor's image at low resolution, as float32 BGR (roughly 0..255)."""
        x0, y0, x1, y1 = box
        source = self._band_average(small, box) if self.extend else small
        map_x = x0 + self.u * (x1 - x0)
        map_y = y0 + self.v * (y1 - y0)
        img = cv2.remap(source, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        img = img.astype(np.float32)
        if self.blur > 0:
            img = cv2.GaussianBlur(img, (0, 0), self.blur)
        img = adjust_saturation(img, self.saturation)
        return img * self.weight


def to_display(img: np.ndarray, width: int, height: int) -> np.ndarray:
    """Clip, convert to 8-bit and upscale to the monitor's full resolution.

    Converting *before* upscaling keeps the expensive full-size resize on
    uint8 data. Bilinear upscaling of an already-blurred tiny image looks
    smooth, so no blur is needed at full resolution.
    """
    small_u8 = np.clip(img, 0, 255).astype(np.uint8)
    return cv2.resize(small_u8, (width, height), interpolation=cv2.INTER_LINEAR)
