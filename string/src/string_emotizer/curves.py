"""A curve an engine computed, as controller events."""

import numpy as np

from .midi_io import Event
from .tempo import TempoMap


# A value that stood this many seconds or more is said again just before it changes.
HOLD = 0.2


def to_events(times: np.ndarray, values: np.ndarray, tempo: TempoMap) -> list[Event]:
    """The samples of a curve (seconds, values from 0 to 1) as (tick, value 0..127) events.

    A controller keeps its value until the next event, so a sample that repeats the value before
    it is left out, and what remains is as dense as the curve moves. Of several samples that fall
    on one tick the last is kept. A value that stood for a while is said once more at the last
    moment before it changes: the events are also read as points joined by lines (in the page, in
    a DAW), and without that point a line would slope across the whole wait.
    """
    if len(times) == 0:
        return []
    times = np.asarray(times, dtype=float)
    ticks = np.rint(tempo.ticks(times)).astype(int)
    steps = np.clip(np.rint(np.asarray(values, dtype=float) * 127), 0, 127).astype(int)
    last_of_tick = np.append(ticks[1:] != ticks[:-1], True)
    times, ticks, steps = times[last_of_tick], ticks[last_of_tick], steps[last_of_tick]
    changed = np.flatnonzero(np.append(True, steps[1:] != steps[:-1]))
    events = []
    for place, at in enumerate(changed):
        before = changed[place - 1] if place else None
        if before is not None and at - 1 > before and times[at - 1] - times[before] >= HOLD:
            events.append((int(ticks[at - 1]), int(steps[at - 1])))
        events.append((int(ticks[at]), int(steps[at])))
    return events
