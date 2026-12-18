"""Borderless fullscreen windows on the side monitors, using OpenCV's HighGUI."""
from __future__ import annotations

import cv2
import numpy as np

from .layout import Rect


class AmbientWindow:
    def __init__(self, name: str, rect: Rect):
        self.name = name
        self.rect = rect
        cv2.namedWindow(name, cv2.WINDOW_NORMAL)
        # Move onto the right monitor first: fullscreen applies to whichever monitor the window is on.
        cv2.moveWindow(name, rect.x, rect.y)
        cv2.resizeWindow(name, rect.w, rect.h)
        cv2.setWindowProperty(name, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
        self.show(np.zeros((rect.h, rect.w, 3), dtype=np.uint8))

    def show(self, image: np.ndarray) -> None:
        cv2.imshow(self.name, image)


def pump_events() -> int:
    """Let the windows repaint and return the pressed key (-1 if none). Must be called every frame."""
    key = cv2.waitKey(1)
    return -1 if key == -1 else key & 0xFF


def close_all() -> None:
    cv2.destroyAllWindows()
