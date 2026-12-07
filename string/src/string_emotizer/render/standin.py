"""The stand-in engine: simple curves of the right kind. It was what stood where the engine
(engine.py) now is, and it is still what renders when the model file is missing.

For each track it computes a combined dynamics curve (the arch of each phrase, a swell on long
notes, a little more when more of the group's tracks sound, a taper at both ends of a phrase)
and a vibrato depth curve (none on short notes, a delayed onset, deeper on longer notes).
"""

import numpy as np

from ..midi_io import Document, Track
from ..project import ProjectState
from ..tempo import TempoMap
from .intent import Intent

GRID_HZ = 100  # the curves are computed at this many samples a second
MARGIN = 0.25  # seconds of curve before a track's first note (none after its last: a track does not grow)

PHRASE_REST = 0.3  # a rest of this many seconds or more ends a phrase
LEVEL = 0.5
ARCH = 0.18  # a phrase rises this much above the level at its middle and falls as much below at its ends
SWELL = 0.06  # a long note rises this much at its middle
LONG_NOTE = 0.6  # seconds
TOGETHER = 0.03  # more for every further track of the group that sounds
TAPER = 0.3  # seconds at both ends of a phrase
TAPER_TO = 0.35  # of the level

NO_VIBRATO = 0.35  # a note of this many seconds or fewer gets none
VIBRATO_FULL = 0.65  # from this length a note gets its whole depth; between the two it grows, without a jump
VIBRATO_RISE = 0.35  # seconds from none to the note's depth
VIBRATO_RELEASE = 0.3  # seconds at the end of the note
VIBRATO_THINNER = 0.95  # for every further track of the group that sounds


def _spans(track: Track, tempo: TempoMap) -> np.ndarray:
    """The track's notes as rows of (start, end) in seconds, in the order they begin (without
    what is no music, unless the track has nothing else)."""
    notes = [note for place, note in enumerate(track.notes) if place not in track.aside] or list(track.notes)
    starts = np.array([note.tick for note in notes])
    ends = starts + np.array([note.dur for note in notes])
    spans = np.column_stack([tempo.seconds(starts), tempo.seconds(ends)])
    return spans[np.argsort(spans[:, 0], kind="stable")]


def _phrases(spans: np.ndarray) -> list[tuple[float, float]]:
    """Stretches of notes with no rest of PHRASE_REST or more inside."""
    phrases = []
    start, end = spans[0]
    for note_start, note_end in spans[1:]:
        if note_start - end >= PHRASE_REST:
            phrases.append((start, end))
            start, end = note_start, note_end
        else:
            end = max(end, note_end)
    phrases.append((start, end))
    return phrases


def _together(spans_of: dict[str, np.ndarray], group: list[str], length: float):
    """How many tracks of a group sound at a time, evened out over a second: (grid, count)."""
    grid = np.arange(0, length + 1 / GRID_HZ, 1 / GRID_HZ)
    count = np.zeros(len(grid))
    for id in group:
        on = np.zeros(len(grid), dtype=bool)
        for start, end in spans_of[id]:
            on[int(start * GRID_HZ):int(np.ceil(end * GRID_HZ)) + 1] = True
        count += on
    window = np.ones(GRID_HZ) / GRID_HZ
    return grid, np.convolve(np.pad(count, GRID_HZ // 2, mode="edge"), window, mode="valid")[:len(grid)]


def _combined(t: np.ndarray, spans: np.ndarray, sounding: np.ndarray, together: np.ndarray) -> np.ndarray:
    level = np.full(len(t), LEVEL)
    gate = np.full(len(t), TAPER_TO)
    for start, end in _phrases(spans):
        first, last = np.searchsorted(t, [start, end])
        inside = t[first:last]
        if len(inside) == 0:
            continue
        length = end - start
        place = (inside - start) / length
        level[first:last] += ARCH * min(1.0, length / 2) * (2 * np.sin(np.pi * place) - 1)
        taper = min(TAPER, length / 3)
        opening = np.clip((inside - start) / taper, 0, 1)
        closing = np.clip((end - inside) / taper, 0, 1)
        gate[first:last] = TAPER_TO + (1 - TAPER_TO) * np.minimum(opening, closing)
    swell = np.zeros(len(t))
    for start, end in spans:
        if end - start >= LONG_NOTE:
            first, last = np.searchsorted(t, [start, end])
            place = (t[first:last] - start) / (end - start)
            swell[first:last] = np.maximum(swell[first:last], SWELL * np.sin(np.pi * place))
    level += swell + TOGETHER * (together - 1)
    if sounding.any():  # between phrases the level goes straight from one to the next
        places = np.arange(len(t))
        level = np.interp(places, places[sounding], level[sounding])
    return np.clip(level * gate, 0, 1)


def _vibrato(t: np.ndarray, spans: np.ndarray, together: np.ndarray) -> np.ndarray:
    depth = np.zeros(len(t))
    for start, end in spans:
        length = end - start
        if length <= NO_VIBRATO:
            continue
        delay = 0.6 * min(1.0, (length - NO_VIBRATO) / (1.5 - NO_VIBRATO))
        target = (0.35 + 0.35 * min(1.0, length / 2)) * min(1.0, (length - NO_VIBRATO) / (VIBRATO_FULL - NO_VIBRATO))
        first, last = np.searchsorted(t, [start, end])
        inside = t[first:last]
        shape = np.clip((inside - start - delay) / VIBRATO_RISE, 0, 1) * np.clip((end - inside) / VIBRATO_RELEASE, 0, 1)
        depth[first:last] = np.maximum(depth[first:last], target * shape)
    return depth * VIBRATO_THINNER ** np.maximum(together - 1, 0)


def intents(doc: Document, state: ProjectState, dynamics: list[str], vibrato: list[str]) -> dict[str, Intent]:
    """An Intent for every track of the two groups. The dynamics of a track are computed from the
    tracks of `dynamics` alone, its vibrato from those of `vibrato` alone."""
    tracks = {track.id: track for track in doc.tracks if track.id in dynamics or track.id in vibrato}
    spans_of = {id: _spans(track, doc.tempo) for id, track in tracks.items()}
    length = float(doc.tempo.seconds(doc.length)) + MARGIN
    grid, together_in_dynamics = _together(spans_of, dynamics, length)
    _, together_in_vibrato = _together(spans_of, vibrato, length)

    made = {}
    for id, spans in spans_of.items():
        begin = max(0.0, spans[:, 0].min() - MARGIN)
        end = spans[:, 1].max()
        t = begin + np.arange(int(np.floor((end - begin) * GRID_HZ + 1e-9)) + 1) / GRID_HZ
        sounding = np.zeros(len(t), dtype=bool)
        for start, stop in spans:
            first, last = np.searchsorted(t, [start, stop])
            sounding[first:max(last, first + 1)] = True
        made[id] = Intent(
            t=t,
            combined=_combined(t, spans, sounding, np.interp(t, grid, together_in_dynamics)) if id in dynamics else None,
            vibrato=_vibrato(t, spans, np.interp(t, grid, together_in_vibrato)) if id in vibrato else None,
            sounding=sounding,
            spans=spans,
        )
    return made
