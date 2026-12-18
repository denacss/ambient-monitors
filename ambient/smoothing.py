"""Temporal smoothing: blend each new ambient frame with the previous one so the
side monitors fade between colours instead of flickering.

>>> THIS FILE IS YOURS TO WRITE (Denacs). <<<
Right now `smooth` just returns the new frame, so the app works, but every
flash and cut on the main screen hits the side monitors instantly.
Run `python -m pytest tests/test_smoothing.py` to check your version.
"""
from __future__ import annotations

import numpy as np


def smooth(previous: np.ndarray | None, current: np.ndarray, amount: float) -> np.ndarray:
    """Blend `current` with `previous` and return the frame to display.

    previous  the frame this function returned last time, or None on the first frame
    current   the newly rendered frame (float32, same shape as previous)
    amount    share of `previous` to keep, 0 <= amount < 1
              0   -> no smoothing, return `current` unchanged
              0.6 -> keep 60% of the old frame, take 40% of the new one

    This is an exponential moving average. With amount=a, a sudden change
    is (1 - a**n) of the way there after n frames.

    Hints:
      - Handle `previous is None` (first frame).
      - Plain numpy arithmetic on the arrays is all you need, and it's
        cheap because the images are tiny.
      - Don't modify `previous` or `current` in place.

    Optional extra, once the basic version works: scene cuts. A movie cut
    to a totally different colour still fades in slowly with a high
    `amount`, which can feel laggy. One idea is to measure how different the
    two frames are (e.g. mean absolute difference) and use a smaller amount
    when they differ a lot. Add your own test for it.
    """
    # TODO(Denacs): implement the exponential moving average described above.
    if previous is None:
        return current

    else:
        difference = np.mean(np.abs(current - previous)) if previous is not None else 0
        cut = 200   # threshold for scene cut

        effective_difference = min(difference / cut, 1.0)  # difference is normalized to [0, 1] range, with cut as the maximum difference
        effective_amount = amount - (effective_difference * amount)

        smoothed_frame = (effective_amount * previous) + ((1 - effective_amount) * current)
        return smoothed_frame
    
    
      
