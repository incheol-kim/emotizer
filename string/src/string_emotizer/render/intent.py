"""What an engine hands over for a track."""

from dataclasses import dataclass

import numpy as np


@dataclass
class Intent:
    """What an engine means for one track, sampled at `t` (seconds): the combined dynamics curve
    and the vibrato depth, each 0..1 or None when the track is not in that group, and where the
    track sounds."""

    t: np.ndarray
    combined: np.ndarray | None
    vibrato: np.ndarray | None
    sounding: np.ndarray
