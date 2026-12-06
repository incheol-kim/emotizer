"""MID-FiLD: single-track MIDI samples with CC1 dynamics curves drawn by composers.

Ryu, Rhyu, Yoon, Kim, Yang, Kim: "MID-FiLD: MIDI Dataset for Fine-Level Dynamics", AAAI 2024.
https://github.com/pozalabs/MID-FiLD (MIT). fetch_data.py puts it into data/midfild/.
"""

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from string_emotizer.meter import bar_starts
from string_emotizer.midi_io import parse_midi

ROOT = Path(__file__).parent / "data" / "midfild" / "MID-FiLD_dataset"

# The dataset's instrument names for the bowed strings, as the families the program knows.
STRINGS = {"string_violin": "violin", "string_viola": "viola", "string_cello": "cello",
           "string_double_bass": "bass", "fiddle": "violin"}
ROLES = ("main_melody", "sub_melody", "pad", "bass", "accompaniment", "riff")


@dataclass
class Sample:
    id: str
    instrument: str  # the dataset's name
    role: str
    mood: str
    split: str  # "train" | "test"
    starts: np.ndarray  # of the notes, seconds, in order
    ends: np.ndarray
    pitches: np.ndarray
    velocities: np.ndarray
    cc_times: np.ndarray  # of the CC1 events, seconds
    cc_values: np.ndarray  # 0..127
    length: float  # seconds: the end of the last note or the last CC event
    bpm: float  # at the start
    beat: float  # seconds a quarter note at the start
    bar_starts: np.ndarray  # seconds at which the bars begin

    @property
    def family(self) -> str | None:
        return STRINGS.get(self.instrument)

    def curve(self, hz: float) -> tuple[np.ndarray, np.ndarray]:
        """The CC1 curve as a controller plays it (each value held until the next), sampled `hz`
        times a second from 0 to the sample's end: (seconds, values 0..127). Before the first
        event the first value stands."""
        t = np.arange(0, self.length + 1e-9, 1 / hz)
        if len(self.cc_times) == 0:
            return t, np.full(len(t), np.nan)
        place = np.clip(np.searchsorted(self.cc_times, t, side="right") - 1, 0, len(self.cc_values) - 1)
        return t, self.cc_values[place].astype(float)

    def sounding(self, t: np.ndarray) -> np.ndarray:
        on = np.zeros(len(t), dtype=bool)
        for start, end in zip(self.starts, self.ends):
            on[np.searchsorted(t, start):np.searchsorted(t, end)] = True
        return on


def _read(row: dict, path: Path) -> Sample | None:
    doc = parse_midi(path.read_bytes())
    if not doc.tracks:
        return None
    track = max(doc.tracks, key=lambda t: len(t.notes))
    notes = sorted(track.notes, key=lambda n: (n.tick, n.pitch))
    starts = np.array([doc.tempo.seconds(n.tick) for n in notes])
    ends = np.array([doc.tempo.seconds(n.tick + n.dur) for n in notes])
    events = track.cc.get(1, ())
    cc_times = np.array([doc.tempo.seconds(tick) for tick, _ in events], dtype=float)
    cc_values = np.array([value for _, value in events], dtype=float)
    length = max(float(ends.max()), float(cc_times.max()) if len(cc_times) else 0.0)
    beat = doc.tempo.changes[0][1] / 1e6
    return Sample(row["id"], row["instrument"], row["track_role"], row["mood"], row["split"], starts, ends,
                  np.array([n.pitch for n in notes]), np.array([n.vel for n in notes]), cc_times, cc_values,
                  length, 60 / beat, beat, bar_starts(doc))


@lru_cache(maxsize=None)
def load(strings_only: bool = True) -> tuple[Sample, ...]:
    """The samples (of the bowed strings, or all), in the order of the metadata file."""
    with open(ROOT / "MID-FiLD_metadata.csv", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    samples = []
    for row in rows:
        if strings_only and row["instrument"] not in STRINGS:
            continue
        sample = _read(row, ROOT / row["split"] / f"{row['id']}.mid")
        if sample is not None and len(sample.cc_times) > 1:
            samples.append(sample)
    return tuple(samples)
