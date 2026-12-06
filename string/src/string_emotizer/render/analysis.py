"""What the tracks of a group are to each other: which carries the melody, which the bass, which
hold and which move, and where the piece as a whole is strong.

Everything is worked out from the notes of the group's tracks alone (the tracks computed
together, project.groups), for every moment of the piece, FRAME_HZ times a second.
"""

from dataclasses import dataclass

import numpy as np

from ..midi_io import Document, Track
from ..project import ProjectState, has_own_curve
from .features import FRAME_HZ, LOWEST, ROLES, in_range, musical_notes

FAMILY = {"vn1": "violin", "vn2": "violin", "va": "viola", "vc": "cello", "cb": "bass"}

# Controllers in which notation programs write a score's dynamics: 7 (volume), 2 (breath, which
# MuseScore uses for the dynamics inside a note). Where a track has a curve on one of them, and
# the number is not one of E, M and V, it says how loud the music is meant, as the velocities do.
DYNAMICS_CONTROLLERS = (7, 2)

WINDOW = 8.0  # seconds over which a voice's part in the texture is judged
ARC_WINDOW = 6.0  # seconds over which the strength of the whole is evened out

_MAIN, _SUB, _PAD, _BASS = (ROLES.index(role) for role in ("main_melody", "sub_melody", "pad", "bass"))


@dataclass
class Line:
    """A track's notes that are music (no key switches), in seconds, in the order they begin."""

    id: str
    family: str
    starts: np.ndarray
    ends: np.ndarray
    pitches: np.ndarray
    velocities: np.ndarray
    marked: np.ndarray | None = None  # for each frame, 0..1: the dynamics a notation program wrote as controllers, if any
    solo: bool = False  # one player, not a section


@dataclass
class Context:
    t: np.ndarray  # the frames' times, from 0 to the end of the piece
    lines: dict[str, Line]
    roles: dict[str, np.ndarray]  # per track: for each frame an index into features.ROLES
    arc: np.ndarray  # for each frame, -1..1: where the group as a whole is weak and strong
    length: float  # seconds
    solos: np.ndarray | None = None  # for each frame, 0..1: a single player is playing (around that moment)
    sections: np.ndarray | None = None  # the same for a section


def _box(values: np.ndarray, seconds: float) -> np.ndarray:
    """The mean over a window of so many seconds around each frame."""
    width = max(1, int(round(seconds * FRAME_HZ)) | 1)
    if len(values) < 2:
        return values.astype(float)
    # mirrored at the ends (a note that begins on the first frame is one note, not a window full of them)
    padded = np.pad(values.astype(float), width // 2, mode="reflect" if len(values) > width // 2 else "edge")
    return np.convolve(padded, np.ones(width) / width, mode="valid")


def lines_of(doc: Document, state: ProjectState, ids: list[str]) -> dict[str, Line]:
    lines = {}
    for track in doc.tracks:
        if track.id not in ids:
            continue
        family = FAMILY[state.tracks[track.id].instrument]
        notes = [note for place, note in enumerate(track.notes) if place not in track.aside]  # (key switches and the like)
        ticks = np.array([note.tick for note in notes], dtype=int)
        lengths = np.array([note.dur for note in notes], dtype=int)
        pitches = np.array([note.pitch for note in notes], dtype=int)
        velocities = np.array([note.vel for note in notes], dtype=float)
        starts, ends = doc.tempo.seconds(ticks), doc.tempo.seconds(ticks + lengths)
        keep = in_range(pitches, family) & (ends > starts)
        order = np.lexsort((pitches[keep], starts[keep]))
        music = musical_notes(starts, ends, pitches, family)
        lines[track.id] = Line(track.id, family, *music, velocities[keep][order], solo=state.tracks[track.id].solo)
    return lines


def _marked(track: Track, doc: Document, state: ProjectState, t: np.ndarray) -> np.ndarray | None:
    """The dynamics a notation program wrote into the track as controller curves, for each frame
    0..1 (the product, when both controllers have one), or None when there are none."""
    marked = None
    for number in DYNAMICS_CONTROLLERS:
        events = track.cc.get(number, ())
        if number in state.cc.values() or not has_own_curve(events):
            continue
        seconds = doc.tempo.seconds(np.array([tick for tick, _ in events]))
        values = np.array([value for _, value in events]) / 127
        held = values[np.clip(np.searchsorted(seconds, t, side="right") - 1, 0, len(values) - 1)]
        marked = held if marked is None else marked * held
    return marked


def _frames(line: Line, t: np.ndarray):
    """Per frame: whether the line sounds, its pitch (of a chord the top), its note's length and
    velocity, and trains of its note beginnings (all, and those that repeat the pitch before)."""
    on = np.zeros(len(t), dtype=bool)
    pitch = np.zeros(len(t))
    length = np.zeros(len(t))
    velocity = np.zeros(len(t))
    begins = np.zeros(len(t))
    repeats = np.zeros(len(t))
    previous = None
    for start, end, p, v in zip(line.starts, line.ends, line.pitches, line.velocities):
        first, last = np.searchsorted(t, [start, end])
        on[first:last] = True
        pitch[first:last] = p
        length[first:last] = end - start
        velocity[first:last] = v
        if first < len(t):
            begins[first] += 1
            repeats[first] += previous == p
        previous = p
    return on, pitch, length, velocity, begins, repeats


def analyse(doc: Document, state: ProjectState, ids: list[str]) -> Context:
    lines = lines_of(doc, state, ids)
    # The piece, for the group, ends where the group's own last note ends: a track outside it
    # that rings longer, or an empty bar at the end of the file, has no part in the computation.
    ends = [line.ends.max() for line in lines.values() if len(line.ends)]
    length = float(max(ends)) if ends else 0.0
    t = np.arange(0, length + 1e-9, 1 / FRAME_HZ)
    for track in doc.tracks:
        if track.id in lines:
            lines[track.id].marked = _marked(track, doc, state, t)
    frames = {id: _frames(line, t) for id, line in lines.items()}
    order = [id for id in ids if id in lines]
    if not order:
        return Context(t, lines, {}, np.zeros(len(t)), length, np.zeros(len(t)), np.zeros(len(t)))

    on = np.array([frames[id][0] for id in order])
    pitch = np.array([frames[id][1] for id in order])
    top_pitch = np.where(on, pitch, -1).max(axis=0)
    eps = 1e-9

    # Each voice over the window around a moment: how much of the time it plays, how high, how
    # varied, how long its notes are, how often it begins a note and how often that note repeats
    # the one before, and how much of the time it is the top voice.
    share, height, variety, held, rate, repeated, on_top, music = [], [], [], [], [], [], [], []
    for place, id in enumerate(order):
        sounding, p, note_length, _, begins, repeats = frames[id]
        weight = _box(sounding, WINDOW)
        mean = _box(sounding * p, WINDOW) / np.maximum(weight, eps)
        spread = np.sqrt(np.maximum(_box(sounding * p * p, WINDOW) / np.maximum(weight, eps) - mean ** 2, 0))
        begun = _box(begins, WINDOW) * FRAME_HZ  # notes a second
        share.append(weight)
        height.append(mean)
        variety.append(spread)
        held.append(_box(sounding * note_length, WINDOW) / np.maximum(weight, eps))
        rate.append(begun)
        repeated.append(_box(repeats, WINDOW) * FRAME_HZ / np.maximum(begun, eps))
        on_top.append(_box(sounding & (p >= top_pitch), WINDOW))
        music.append((mean - LOWEST[lines[id].family]) / 36)
    share, height, variety, held, rate, repeated, on_top, music = (
        np.array(a) for a in (share, height, variety, held, rate, repeated, on_top, music))

    playing = share > 0.15
    many = playing.sum(axis=0)
    # The bass: the lowest of three or more voices (of fewer, only a contrabass), when it is an
    # instrument that carries a bass: a cello or contrabass, or a viola where neither plays.
    family = np.array([lines[id].family for id in order])
    low_strings = np.isin(family, ("cello", "bass"))
    may_carry = low_strings[:, None] | ((family == "viola")[:, None] & ~(playing & low_strings[:, None]).any(axis=0))
    lowest = np.where(playing, height, np.inf).argmin(axis=0)
    bass = np.zeros_like(playing)
    columns = np.arange(len(t))
    bass[lowest, columns] = (many >= 3) | ((family == "bass")[lowest] & (many >= 2))
    bass &= playing & may_carry

    # Who plays beside whom around each moment: single players, sections, or both (the engine
    # draws a player among sections differently from one among players, when asked to).
    solo = np.array([lines[id].solo for id in order])[:, None]
    solos_play, sections_play = (playing & solo).any(axis=0), (playing & ~solo).any(axis=0)

    # The melody: the voice that moves most like one. Being on top counts, so does a varied line,
    # notes that do not repeat, and playing high in the instrument's own range.
    tune = (0.7 * on_top + 0.8 * np.clip(variety / 5, 0, 1) + 0.5 * (1 - repeated) * np.clip(rate, 0, 1)
            + 0.3 * np.clip(music, 0, 1))
    tune = np.where(playing & ~bass, tune * np.clip(share / 0.3, 0, 1), -1)
    leader = tune.argmax(axis=0)
    main = np.zeros_like(playing)
    main[leader, columns] = tune.max(axis=0) > 0
    main[:, many <= 1] = playing[:, many <= 1]  # a voice alone is the melody
    bass &= ~main

    pad = ~main & ~bass & (held >= 2.0) & (rate <= 0.6)
    role_of = np.full(playing.shape, _SUB)
    role_of[pad] = _PAD
    role_of[bass] = _BASS
    role_of[main] = _MAIN
    roles = {id: role_of[place] for place, id in enumerate(order)}

    # Where the piece is strong: more voices, a higher top, more notes, and louder where the file's
    # velocities say so (they count only when they vary: a file of one velocity says nothing).
    any_on = on.any(axis=0)

    def standing(values):
        values = _box(values, ARC_WINDOW)
        middle, spread = values[any_on].mean() if any_on.any() else 0.0, values[any_on].std() if any_on.any() else 0.0
        return (values - middle) / spread if spread > 1e-6 else np.zeros(len(t))

    # How loud each voice is meant: its velocity, times the dynamics written as controllers.
    velocity = np.array([frames[id][3] * (lines[id].marked if lines[id].marked is not None else 1.0) for id in order])
    loud = (velocity * on).sum(axis=0) / np.maximum(on.sum(axis=0), 1)
    says_something = any_on.any() and loud[any_on].std() > 3
    arc = (0.5 * standing(on.sum(axis=0)) + 0.4 * standing(np.where(any_on, top_pitch, np.nan_to_num(top_pitch[any_on].mean() if any_on.any() else 0)))
           + 0.3 * standing(np.array([frames[id][4] for id in order]).sum(axis=0))
           + (0.7 * standing(np.where(any_on, loud, loud[any_on].mean() if any_on.any() else 0)) if says_something else 0))
    return Context(t, lines, roles, np.tanh(_box(arc, 3.0) * 0.7), length, _box(solos_play, 2.0), _box(sections_play, 2.0))
