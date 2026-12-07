"""Where a tick is in seconds, and back: the tempo map of a MIDI file."""

from dataclasses import dataclass
from functools import cached_property

import numpy as np

# Microseconds per quarter note of a file that names no tempo: 120 beats a minute.
DEFAULT_TEMPO = 500_000
# The beats a minute a tempo can be set to, and the most microseconds a file's three bytes hold.
BPM_RANGE = (5.0, 999.0)
_LARGEST = 0xFFFFFF


def scaled(tempo: int, was: int, becomes: int) -> int:
    """A tempo (microseconds a quarter note) of a file whose first tempo `was` and `becomes`
    another: changed in the same proportion, to a whole number a file can hold. A half goes up
    (the page does the same sum: web/geometry.js, atBpm)."""
    return min(max((2 * tempo * becomes + was) // (2 * was), 1), _LARGEST)


@dataclass(frozen=True)
class TempoMap:
    """ppq ticks make a quarter note; `changes` are (tick, microseconds per quarter note), in order,
    the first at tick 0. Use `TempoMap.of` for changes as a file gives them."""

    ppq: int
    changes: tuple[tuple[int, int], ...]

    @classmethod
    def of(cls, ppq: int, changes) -> "TempoMap":
        """From changes in any order: of several at one tick the later stays, and a file that
        says nothing at tick 0 begins at 120."""
        by_tick = {0: DEFAULT_TEMPO}
        for tick, tempo in sorted(changes, key=lambda change: change[0]):  # stable: the later of a tick comes last
            by_tick[tick] = tempo
        return cls(ppq, tuple(sorted(by_tick.items())))

    @property
    def bpm(self) -> float:
        """The tempo the file begins with, in beats (quarter notes) a minute."""
        return 60e6 / self.changes[0][1]

    def at_bpm(self, bpm: float | None) -> "TempoMap":
        """The map when the piece begins at `bpm` beats a minute, and not at what the file says:
        every change of tempo in the same proportion. None, or the file's own tempo to the
        hundredth it is shown with, is the map itself. A tempo outside BPM_RANGE is a ValueError."""
        if bpm is None:
            return self
        if not BPM_RANGE[0] <= bpm <= BPM_RANGE[1]:  # (a NaN is not between them either)
            raise ValueError(f"{bpm!r} is not a tempo ({BPM_RANGE[0]:g} to {BPM_RANGE[1]:g} beats a minute)")
        if abs(bpm - self.bpm) < 0.005:
            return self
        was, becomes = self.changes[0][1], int(60e6 / bpm + 0.5)
        return TempoMap(self.ppq, tuple((tick, scaled(tempo, was, becomes)) for tick, tempo in self.changes))

    @cached_property
    def _table(self):
        ticks = np.array([tick for tick, _ in self.changes], dtype=float)
        per_tick = np.array([tempo for _, tempo in self.changes], dtype=float) / (1e6 * self.ppq)  # seconds a tick
        starts = np.concatenate([[0.0], np.cumsum(np.diff(ticks) * per_tick[:-1])])  # seconds at each change
        return ticks, per_tick, starts

    def seconds(self, ticks):
        """Seconds from the start, of a tick or of an array of ticks."""
        at, per_tick, starts = self._table
        ticks = np.asarray(ticks, dtype=float)
        stretch = np.clip(np.searchsorted(at, ticks, side="right") - 1, 0, len(at) - 1)
        seconds = starts[stretch] + (ticks - at[stretch]) * per_tick[stretch]
        return seconds if seconds.ndim else float(seconds)

    def ticks(self, seconds):
        """The tick (not rounded) at so many seconds, or an array of them."""
        at, per_tick, starts = self._table
        seconds = np.asarray(seconds, dtype=float)
        stretch = np.clip(np.searchsorted(starts, seconds, side="right") - 1, 0, len(at) - 1)
        ticks = at[stretch] + (seconds - starts[stretch]) / per_tick[stretch]
        return ticks if ticks.ndim else float(ticks)
