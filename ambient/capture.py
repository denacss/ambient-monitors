"""Screen capture backends.

dxcam  Uses Windows' DXGI Desktop Duplication API. Fast, and it only returns a
       frame when the screen actually changed. Windows only.
mss    Portable fallback (Windows, macOS, Linux). Copies the whole screen through
       the CPU every time, so expect noticeably higher CPU use.

Both return a full-resolution BGR or BGRA uint8 frame, or None when nothing changed.
"""
from __future__ import annotations

import numpy as np

from .layout import Rect


class DxcamCapture:
    name = "dxcam"

    def __init__(self, output_idx: int):
        import dxcam  # imported here so the app still starts on machines without it

        self._camera = dxcam.create(output_idx=output_idx, output_color="BGR")
        if self._camera is None:
            raise RuntimeError(f"dxcam could not open output {output_idx}")

    def grab(self) -> np.ndarray | None:
        return self._camera.grab()

    def close(self) -> None:
        release = getattr(self._camera, "release", None)
        if release is not None:
            release()


class MssCapture:
    name = "mss"

    def __init__(self, rect: Rect):
        import mss

        self._sct = mss.mss()
        self._region = {"left": rect.x, "top": rect.y, "width": rect.w, "height": rect.h}

    def grab(self) -> np.ndarray | None:
        # BGRA; the alpha channel is dropped after downscaling, where it's cheap.
        return np.asarray(self._sct.grab(self._region))

    def close(self) -> None:
        self._sct.close()


def list_dxcam_outputs() -> str:
    try:
        import dxcam

        return dxcam.output_info()
    except Exception as exc:  # noqa: BLE001 - informational only
        return f"(dxcam not available: {exc})"


def create_capture(backend: str, output_idx: int, rect: Rect):
    """Open the requested backend. "auto" prefers dxcam and falls back to mss."""
    if backend in ("auto", "dxcam"):
        try:
            return DxcamCapture(output_idx)
        except Exception as exc:  # noqa: BLE001
            if backend == "dxcam":
                raise
            print(f"[capture] dxcam unavailable ({exc}); falling back to mss (higher CPU use)")
    return MssCapture(rect)
