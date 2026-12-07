"""What an engine hands over for a track."""

from dataclasses import dataclass

import numpy as np


@dataclass
class Intent:
    """What an engine means for one track, sampled at `t` (seconds): the combined dynamics curve
    and the vibrato depth, each 0..1 or None when the track is not in that group, where the
    track sounds, and the notes it plays (those that are music), each as (start, end) in seconds."""

    t: np.ndarray
    combined: np.ndarray | None
    vibrato: np.ndarray | None
    sounding: np.ndarray
    spans: np.ndarray | None = None
