"""Render a still image through the pipeline onto simulated monitors and save the result.

Useful for tuning settings without a movie playing, and for README screenshots:

    python -m ambient.preview screenshot.png --out preview.png
    python -m ambient.preview screenshot.png --layout left,right,top --config config.json
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import cv2
import numpy as np

from .config import load_config
from .layout import Rect, build_sample_map
from .processing import SideRenderer, content_box, downscale, to_display


def simulated_layout(main: Rect, sides: list[str]) -> dict[str, Rect]:
    """Same-size monitors placed flush against the main one."""
    offsets = {"left": (-main.w, 0), "right": (main.w, 0), "top": (0, -main.h), "bottom": (0, main.h)}
    return {s: Rect(main.x + offsets[s][0], main.y + offsets[s][1], main.w, main.h) for s in sides}


def render_preview(image: np.ndarray, sides: list[str], cfg, bezel: int = 12) -> np.ndarray:
    h, w = image.shape[:2]
    main = Rect(0, 0, w, h)
    small = downscale(image, cfg.work_width)
    sh, sw = small.shape[:2]
    box = content_box(small) if cfg.remove_black_bars else (0, 0, sw - 1, sh - 1)
    scale = w / cfg.work_width

    placed = {"main": (main, image)}
    for side, rect in simulated_layout(main, sides).items():
        out_w, out_h = max(4, math.ceil(rect.w / scale)), max(4, math.ceil(rect.h / scale))
        renderer = SideRenderer(build_sample_map(main, rect, side, out_w, out_h, cfg.strip_depth, cfg.sampling), cfg)
        placed[side] = (rect, to_display(renderer.render(small, box), rect.w, rect.h))

    # Canvas covering all monitors, with dark bezels between them.
    x0 = min(r.x for r, _ in placed.values())
    y0 = min(r.y for r, _ in placed.values())
    x1 = max(r.right for r, _ in placed.values())
    y1 = max(r.bottom for r, _ in placed.values())
    canvas = np.full((y1 - y0, x1 - x0, 3), 18, dtype=np.uint8)
    for rect, img in placed.values():
        top, left = rect.y - y0, rect.x - x0
        canvas[top:top + rect.h, left:left + rect.w] = img
        cv2.rectangle(canvas, (left, top), (left + rect.w - 1, top + rect.h - 1), (18, 18, 18), bezel)
    return canvas


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("image", type=Path, help="screenshot or movie frame")
    parser.add_argument("--layout", default="left,right", help="comma-separated sides, e.g. left,right,top")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--out", type=Path, default=Path("preview.png"))
    args = parser.parse_args(argv)

    image = cv2.imread(str(args.image), cv2.IMREAD_COLOR)
    if image is None:
        raise SystemExit(f"Could not read image: {args.image}")
    sides = [s.strip() for s in args.layout.split(",") if s.strip()]
    canvas = render_preview(image, sides, load_config(args.config))
    cv2.imwrite(str(args.out), canvas)
    print(f"Saved {args.out} ({canvas.shape[1]}x{canvas.shape[0]})")


if __name__ == "__main__":
    main()
