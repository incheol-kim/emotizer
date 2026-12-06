"""What the dynamics model is told about a line of notes: a row of numbers for every moment.

The same function makes the rows when the model is trained (string/research/) and when the
program renders, so the two cannot drift apart. FEATURES names the columns in order; a model
file records the list it was trained with, and one made for another list is refused.
"""

import numpy as np

FRAME_HZ = 20  # rows a second: the model's curve is this fine and is drawn smoother afterwards

FAMILIES = ("violin", "viola", "cello", "bass")
ROLES = ("main_melody", "sub_melody", "pad", "bass")

# The lowest note each instrument plays (bass: with the low extension). A note below it is a key
# switch of a sample library, not music, and takes no part. Neither does a note above anything
# the instrument is asked to play, harmonics included (key switches are put there too). What is
# no music whatever the instrument is told apart before (notes.py; Track.aside).
LOWEST = {"violin": 55, "viola": 48, "cello": 36, "bass": 23}
HIGHEST = {"violin": 108, "viola": 100, "cello": 96, "bass": 86}

# How lively a curve is: (how far it travels in a second, how wide it stands around its middle),
# both in parts of its own range. In training these are measured on the curve a composer drew, so
# that the model learns what a quiet hand and a busy hand each do with the same notes; when the
# program renders, it asks for a curve of this liveliness; the engine then widens the curve to the
# width of drawn curves, and the strength of the render widens it further.
DEFAULT_STYLE = (0.34, 0.22)  # the middle of MID-FiLD's string curves, where the model also answers the test samples best

PHRASE_REST = 0.3  # a rest of this many seconds or more ends a phrase
EDGE = 4.0  # seconds from the start and before the end of a piece in which "near the edge" runs from 0 to 1

FEATURES = (
    "sounding",
    "since_onset", "to_end", "note_length", "place_in_note",
    "pitch_from_mean", "pitch_in_range",
    "rest_before", "rest_after", "since_last_note", "until_next_note",
    "place_in_phrase", "phrase_length", "since_phrase_start", "to_phrase_end",
    "interval_from_previous", "interval_to_next",
    "bar_sin", "bar_cos",
    "from_piece_start", "to_piece_end",
    "tempo", "notes_together",
    *(f"role_{role}" for role in ROLES),
    *(f"family_{family}" for family in FAMILIES),
    "style_travel", "style_width",
)


def liveliness_of(curve: np.ndarray, sounding: np.ndarray, hz: float = FRAME_HZ) -> tuple[float, float]:
    """How lively a drawn curve is (see DEFAULT_STYLE): how far it travels in a second and how
    wide it stands around its middle, where notes sound. `curve` is between its low and its high
    (0..1), a value every 1/hz seconds."""
    both = sounding[1:] & sounding[:-1]
    travel = float(np.abs(np.diff(curve))[both].mean() * hz) if both.any() else 0.0
    return travel, float(curve[sounding].std()) if sounding.any() else 0.0


def in_range(pitches: np.ndarray, family: str) -> np.ndarray:
    """For each pitch whether the instrument plays it."""
    return (pitches >= LOWEST[family]) & (pitches <= HIGHEST[family])


def musical_notes(starts, ends, pitches, family: str):
    """The notes that are music: those within the instrument's range, as arrays in the order they begin."""
    starts, ends, pitches = (np.asarray(a, dtype=float) for a in (starts, ends, pitches))
    keep = in_range(pitches, family) & (ends > starts)
    order = np.lexsort((pitches[keep], starts[keep]))  # of notes that begin together the top one last
    return starts[keep][order], ends[keep][order], pitches[keep][order]


def phrases_of(starts: np.ndarray, ends: np.ndarray) -> np.ndarray:
    """For each note (in the order they begin) the number of its phrase: a new one after a rest."""
    numbers = np.zeros(len(starts), dtype=int)
    reach = -np.inf
    for i, (start, end) in enumerate(zip(starts, ends)):
        if i and start - reach >= PHRASE_REST:
            numbers[i] = numbers[i - 1] + 1
        elif i:
            numbers[i] = numbers[i - 1]
        reach = max(reach, end)
    return numbers


def frame_features(starts, ends, pitches, *, family: str, role, length: float, bar_starts,
                   beat_seconds: float, style: tuple[float, float] = DEFAULT_STYLE,
                   hz: float = FRAME_HZ) -> tuple[np.ndarray, np.ndarray]:
    """(t, rows): the times of the frames from 0 to `length`, and for each the FEATURES.

    starts, ends, pitches: the notes of one track in seconds; family: one of FAMILIES; role: one
    of ROLES, or for every frame its place in ROLES (a voice's role changes in a piece); bar_starts: the seconds at which bars begin (at least one, at or before 0);
    beat_seconds: the length of a quarter note, one number or one for every frame; style: how lively
    the curve is to be (see DEFAULT_STYLE).
    """
    starts, ends, pitches = musical_notes(starts, ends, pitches, family)
    t = np.arange(0, length + 1e-9, 1 / hz)
    rows = np.zeros((len(t), len(FEATURES)), dtype=np.float32)
    column = {name: place for place, name in enumerate(FEATURES)}

    bar_starts = np.asarray(bar_starts, dtype=float)
    bar = np.clip(np.searchsorted(bar_starts, t, side="right") - 1, 0, len(bar_starts) - 1)
    beat_seconds = np.broadcast_to(np.asarray(beat_seconds, dtype=float), t.shape)
    bar_length = np.diff(bar_starts, append=bar_starts[-1] + (bar_starts[-1] - bar_starts[-2] if len(bar_starts) > 1 else 4 * beat_seconds[-1]))
    phase = 2 * np.pi * (t - bar_starts[bar]) / bar_length[bar]
    rows[:, column["bar_sin"]] = np.sin(phase)
    rows[:, column["bar_cos"]] = np.cos(phase)
    rows[:, column["from_piece_start"]] = np.clip(t / EDGE, 0, 1)
    rows[:, column["to_piece_end"]] = np.clip((length - t) / EDGE, 0, 1)
    rows[:, column["tempo"]] = np.log(60 / beat_seconds / 100)
    if isinstance(role, str):
        rows[:, column[f"role_{role}"]] = 1
    else:
        role = np.asarray(role)
        for place, name in enumerate(ROLES):
            rows[role == place, column[f"role_{name}"]] = 1
    rows[:, column[f"family_{family}"]] = 1
    rows[:, column["style_travel"]] = style[0]
    rows[:, column["style_width"]] = style[1]
    if len(starts) == 0:
        return t, rows

    mean_pitch = pitches.mean()
    phrase = phrases_of(starts, ends)
    phrase_start = np.array([starts[phrase == p].min() for p in range(phrase.max() + 1)])
    phrase_end = np.array([ends[phrase == p].max() for p in range(phrase.max() + 1)])
    reach_before = np.concatenate([[-np.inf], np.maximum.accumulate(ends)[:-1]])  # where the notes before each one end
    rest_before = np.clip(starts - reach_before, 0, 30)
    next_start = np.concatenate([starts[1:], [np.inf]])
    rest_after = np.clip(next_start - ends, 0, 30)
    previous_pitch = np.concatenate([[pitches[0]], pitches[:-1]])
    next_pitch = np.concatenate([pitches[1:], [pitches[-1]]])

    # The note of a moment is the one that began last among those sounding (of a chord: the top).
    current = np.full(len(t), -1)
    together = np.zeros(len(t))
    for i in range(len(starts)):
        first, last = np.searchsorted(t, [starts[i], ends[i]])
        current[first:last] = i
        together[first:last] += 1
    on = current >= 0
    i = current[on]
    since = t[on] - starts[i]
    rows[on, column["sounding"]] = 1
    rows[on, column["since_onset"]] = np.log1p(since)
    rows[on, column["to_end"]] = np.log1p(ends[i] - t[on])
    rows[on, column["note_length"]] = np.log1p(ends[i] - starts[i])
    rows[on, column["place_in_note"]] = since / (ends[i] - starts[i])
    rows[on, column["rest_before"]] = np.log1p(rest_before[i])
    rows[on, column["rest_after"]] = np.log1p(rest_after[i])
    rows[on, column["interval_from_previous"]] = (pitches[i] - previous_pitch[i]) / 12
    rows[on, column["interval_to_next"]] = (next_pitch[i] - pitches[i]) / 12
    rows[on, column["notes_together"]] = np.minimum(together[on], 4) / 4
    p = phrase[i]
    span = np.maximum(phrase_end[p] - phrase_start[p], 1e-6)
    rows[on, column["place_in_phrase"]] = np.clip((t[on] - phrase_start[p]) / span, 0, 1)
    rows[on, column["phrase_length"]] = np.log1p(span)
    rows[on, column["since_phrase_start"]] = np.log1p(np.maximum(t[on] - phrase_start[p], 0))
    rows[on, column["to_phrase_end"]] = np.log1p(np.maximum(phrase_end[p] - t[on], 0))

    # Every moment, sounding or not, knows the note before it (its pitch) and its distance from
    # the notes around it.
    last_begun = np.clip(np.searchsorted(starts, t, side="right") - 1, 0, len(starts) - 1)
    held = np.where(on, current, last_begun)
    rows[:, column["pitch_from_mean"]] = (pitches[held] - mean_pitch) / 12
    rows[:, column["pitch_in_range"]] = (pitches[held] - LOWEST[family]) / 36
    off = ~on
    reach = np.maximum.accumulate(ends)
    ended = np.searchsorted(starts, t[off], side="right") - 1  # the notes begun so far
    since_last = np.where(ended >= 0, t[off] - reach[np.clip(ended, 0, None)], 30.0)
    upcoming = np.searchsorted(starts, t[off], side="right")
    until_next = np.where(upcoming < len(starts), starts[np.clip(upcoming, None, len(starts) - 1)] - t[off], 30.0)
    rows[off, column["since_last_note"]] = np.log1p(np.clip(since_last, 0, 30))
    rows[off, column["until_next_note"]] = np.log1p(np.clip(until_next, 0, 30))
    return t, rows
