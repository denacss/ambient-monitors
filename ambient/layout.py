"""Monitor geometry: where each side monitor sits relative to the main one,
and which part of the main screen each side-monitor pixel should sample.

Everything here is pure math on rectangles from the OS desktop layout, so it
runs once at startup and is easy to unit test.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SIDES = ("left", "right", "top", "bottom")


@dataclass(frozen=True)
class Rect:
    """A monitor's rectangle in virtual-desktop pixels (same space as the OS display settings)."""

    x: int
    y: int
    w: int
    h: int

    @property
    def right(self) -> int:
        return self.x + self.w

    @property
    def bottom(self) -> int:
        return self.y + self.h


def _gaps(main: Rect, other: Rect) -> dict[str, int]:
    """Signed distance from each edge of `main` to `other` (negative = they overlap on that axis)."""
    return {
        "right": other.x - main.right,
        "left": main.x - other.right,
        "bottom": other.y - main.bottom,
        "top": main.y - other.bottom,
    }


def classify_side(main: Rect, other: Rect) -> str | None:
    """Which side of `main` the `other` monitor is on, or None if they overlap (e.g. duplicated displays).

    For a monitor placed diagonally, the axis with the larger separation wins.
    """
    side, gap = max(_gaps(main, other).items(), key=lambda kv: kv[1])
    return side if gap >= 0 else None


def gap_between(main: Rect, other: Rect, side: str) -> int:
    """Pixels of empty desktop space between the two monitors on the given side (usually 0)."""
    return max(0, _gaps(main, other)[side])


SAMPLING_MODES = ("extend", "mirror", "stretch")  

@dataclass
class SampleMap:
    """Per-pixel lookup for a side monitor's (downscaled) output image.

    u, v         where to sample the main screen, normalised to 0..1 across the
                 *content* area (so black bars can be cropped per frame cheaply).
    distance     how far that pixel is from the main monitor's edge, measured in
                 main-monitor widths (left/right) or heights (top/bottom).
    side, mode, strip_depth
                 kept so the renderer knows which way to average the edge band.
    """

    u: np.ndarray
    v: np.ndarray
    distance: np.ndarray
    side: str = "right"
    mode: str = "extend"
    strip_depth: float = 0.1


def build_sample_map(
    main: Rect, other: Rect, side: str, out_w: int, out_h: int, strip_depth: float, mode: str = "extend"
) -> SampleMap:
    """Map every pixel of a side monitor to a point on the main screen.

    Along the shared edge, positions are matched through the real desktop
    layout, so a monitor that sits lower than the main one samples the lower
    part of the picture (and clamps to the edge where it extends past it).

    Away from the main monitor, it depends on `mode`:

    extend  Every pixel samples the middle of a band of thickness `strip_depth`
            along the main screen's edge (the renderer averages across that
            band). The light just continues outward, like Ambilight. Motion on
            the main screen changes the colour but can't appear to move the
            wrong way.
    mirror  The outer `strip_depth` of the main screen is shown flipped, so the
            colour is seamless at the bezel and there's more detail, but
            horizontal motion runs in the opposite direction on the side monitor.
    """
    if side not in SIDES:
        raise ValueError(f"side must be one of {SIDES}, got {side!r}")
    if mode not in SAMPLING_MODES:
        raise ValueError(f"mode must be one of {SAMPLING_MODES}, got {mode!r}")
    cols = (np.arange(out_w, dtype=np.float32) + 0.5) / out_w  # 0..1, left -> right
    rows = (np.arange(out_h, dtype=np.float32) + 0.5) / out_h  # 0..1, top -> bottom
    gap = gap_between(main, other, side)
    # How far into the main screen to sample, per step t (0 = shared edge, 1 = far edge).
    # extend: always the middle of the edge band. mirror: further inwards as t grows.
    if mode == "extend":
        depth = lambda t: np.full_like(t, strip_depth / 2)
    elif mode == "mirror":
        depth = lambda t: strip_depth * t
    elif mode == "stretch":
        depth = lambda t: strip_depth * (1 - t) 


    if side in ("left", "right"):
        t = cols if side == "right" else 1.0 - cols  # 0 at the shared edge, 1 at the far edge
        u_line = 1.0 - depth(t) if side == "right" else depth(t)
        y = other.y + rows * other.h
        v_line = np.clip((y - main.y) / main.h, 0.0, 1.0)
        dist_line = (gap + t * other.w) / main.w
        u = np.broadcast_to(u_line[None, :], (out_h, out_w))
        v = np.broadcast_to(v_line[:, None], (out_h, out_w))
        distance = np.broadcast_to(dist_line[None, :], (out_h, out_w))
    else:
        t = rows if side == "bottom" else 1.0 - rows
        v_line = 1.0 - depth(t) if side == "bottom" else depth(t)
        x = other.x + cols * other.w
        u_line = np.clip((x - main.x) / main.w, 0.0, 1.0)
        dist_line = (gap + t * other.h) / main.h
        u = np.broadcast_to(u_line[None, :], (out_h, out_w))
        v = np.broadcast_to(v_line[:, None], (out_h, out_w))
        distance = np.broadcast_to(dist_line[:, None], (out_h, out_w))

    as_f32 = lambda a: np.ascontiguousarray(a, dtype=np.float32)  # noqa: E731
    return SampleMap(as_f32(u), as_f32(v), as_f32(distance), side, mode, strip_depth)
