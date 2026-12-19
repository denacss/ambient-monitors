"""Temporal smoothing: blend each new ambient frame with the previous one so the
side monitors fade between colours instead of flickering.

Run `python -m pytest tests/test_smoothing.py` to check your version.
"""
from __future__ import annotations

import numpy as np


def smooth(previous: np.ndarray | None, current: np.ndarray, amount: float, cut_threshold: float = 150.0) -> np.ndarray:
    """Blend the current frame with the previous one, keeping `amount` of the previous frame.

    The smoothing adapts: the bigger the change between frames, the less of the
    previous frame is kept, so scene cuts are followed quickly.
    """

    if previous is None:
      return current

    else:
      
      difference = np.mean(np.abs(current - previous))
      cut = cut_threshold   # threshold for scene cut

      effective_difference = min(difference / cut, 1.0)  # difference is normalized to [0, 1] range, with cut as the maximum difference
      effective_amount = amount - (effective_difference * amount)

      smoothed_frame = (effective_amount * previous) + ((1 - effective_amount) * current)
      return smoothed_frame
    
      
