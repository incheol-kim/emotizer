"""From an engine's curves to what is written: how strong (the intensity), and the combined
dynamics curve divided between M and E when both are in use.

M chooses the dynamic layer an instrument plays, and with it the timbre; E is the volume. So M
takes the large flow of the combined curve and E the detail inside it, and it is E that closes
the sound, since many instruments still sound with M at nothing.
"""

import numpy as np

from ..project import STRENGTHS, strength

# How far a curve is taken from its middle, by the strength of the render: the five strengths that
# have names. A strength is a number from 0 to 1 (project.STRENGTHS says where each name stands),
# and one between two names draws evenly between what they draw, from nothing at 0.
INTENSITY = {"subtle": 0.4, "mild": 0.7, "normal": 1.0, "aggressive": 1.4, "extreme": 1.9}
_PLACES = np.array([0.0] + [STRENGTHS[name] for name in INTENSITY])
_FACTORS = np.array([0.0] + list(INTENSITY.values()))


def factor_of(intensity) -> float:
    """By how much a strength (a name, or a number from 0 to 1) multiplies."""
    return float(np.interp(strength(intensity), _PLACES, _FACTORS))

# Where E stands when the combined curve is at its large flow: below the top, so that E has room
# to rise above the flow as well as to fall below it.
E_REFERENCE = 0.8

# How slow "the large flow" is: the width (standard deviation, seconds) of the smoothing that makes M.
FLOW_SECONDS = 1.0

_KNEE = 0.1  # the outer tenth of the range at each end is where a curve is pressed in, not cut off


def _soften(curve: np.ndarray, low: bool) -> np.ndarray:
    """Into 0..1 without corners: the middle as it is, what goes beyond 0.9 pressed towards 1
    (and, with `low`, what goes below 0.1 towards 0)."""
    top = 1 - _KNEE
    out = np.where(curve > top, top + _KNEE * np.tanh((curve - top) / _KNEE), curve)
    if low:
        out = np.where(curve < _KNEE, _KNEE - _KNEE * np.tanh((_KNEE - curve) / _KNEE), out)
    return out


def apply_intensity(curve: np.ndarray, sounding: np.ndarray, intensity, *, around_mean: bool) -> np.ndarray:
    """The curve made stronger or weaker, by a strength (a name, or a number from 0 to 1).

    `around_mean` (the dynamics): what departs from the mean of the sounding stretches is
    multiplied, so a strong render has louder peaks and softer valleys. Otherwise (the vibrato)
    the curve is multiplied as it is, and nothing stays nothing.
    """
    factor = factor_of(intensity)
    if not around_mean:
        return _soften(curve * factor, low=False)
    middle = curve[sounding].mean() if sounding.any() else curve.mean() if len(curve) else 0.0
    return _soften(middle + (curve - middle) * factor, low=True)


def _smooth(curve: np.ndarray, sigma: float) -> np.ndarray:
    """The curve under a Gaussian window of `sigma` samples, mirrored at its ends."""
    half = int(np.ceil(3 * sigma))
    if half < 1 or len(curve) < 2:
        return curve.copy()
    window = np.exp(-0.5 * (np.arange(-half, half + 1) / sigma) ** 2)
    padded = np.pad(curve, half, mode="reflect" if len(curve) > half else "edge")
    return np.convolve(padded, window / window.sum(), mode="valid")


def split(combined: np.ndarray, sounding: np.ndarray, dt: float, e_reference: float = E_REFERENCE,
          flow_seconds: float = FLOW_SECONDS, *, flow_of: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """The combined curve as (M, E), such that M times E (over E's reference) is the combined curve.

    M is the combined curve smoothed, taken across the rests from one sounding stretch to the
    next, so that a rest does not pull the layer down. E is what remains: the shape of the notes
    and the closing of the sound.

    `flow_of`: the curve whose large flow M is, when it is not `combined` itself: the curve
    before its notes were begun and ended anew (envelope.py). How a note is begun is detail; it
    does not move the layer the instrument plays, and E takes all of it.
    """
    flow = combined if flow_of is None else flow_of
    if sounding.any() and not sounding.all():
        places = np.arange(len(combined))
        flow = np.interp(places, places[sounding], flow[sounding])
    m = np.clip(_smooth(flow, flow_seconds / dt), 0, 1)
    e = np.clip(e_reference * combined / np.maximum(m, 0.05), 0, 1)
    return m, e
