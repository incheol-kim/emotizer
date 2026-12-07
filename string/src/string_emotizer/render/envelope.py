"""The beginning and the end of notes: the attack and the release.

Two settings between 0 (fast) and 1 (slow). In the middle, 0.5, the curve is as the engine drew it.

Towards slow a note is begun lower and drawn up over a longer time (the attack), and is let die
away earlier and further (the release). Neither is a factor on the curve: every note is given as
much as it can take. A long note after a rest takes all of it; one that follows another without
a rest less; one arrived at from quick notes less again; a short note none, since a dip on every
short note is heard as pumping and keeps the note from reaching its level. However deep, a note
is back at its level by its middle. Where the line is loud a beginning keeps more of its bite.

Towards fast what the curve already has of the two is taken away: a note that swells in is begun
nearer to where it arrives, one that fades is held longer and ends less low. Nothing is raised
above what the note reaches by itself.

Everything is continuous: where a note follows another, the first comes down to where the second
begins. A controller that jumps at the moment a note begins is heard as a fault.
"""

import numpy as np

from .features import PHRASE_REST

NEUTRAL = 0.5  # the curve as the engine drew it

TOGETHER = 0.03  # notes that begin within this many seconds of each other begin together (a chord)
JOINED = 0.1  # with no more than this many seconds of rest before it a note follows the one before
HELD = 0.3  # a note that sounds on for longer than this under another's beginning or end is held under it
UNDER = 0.3  # ... and that beginning or end is drawn with this much of its weight: the dip would dent the held note

# The slow attack. At the slowest a note that takes all of it begins this much below its level,
ATTACK_DEEPEST = 0.5
# is drawn up in this many seconds (just beside the middle, at the slowest), but in no more than
# this much of its own length,
ATTACK_SECONDS = (0.25, 1.2)
ATTACK_OF_NOTE = 0.5
# and takes none of it when it is this short, all of it from this length (seconds until the next note begins).
ATTACK_LENGTHS = (0.35, 1.2)
ATTACK_JOINED = 0.65  # a note that follows another without a rest takes this much (a change of bow, not a new breath)
ARRIVED = 0.4  # ... and only this much of that when the note before it was quick (shorter than the first of
ARRIVED_FROM = (0.2, 0.6)  # these; from the second on, all): a note that a run arrives at is not swelled into
LOUD_KEEPS = 0.4  # where the line is at its loudest a beginning is this much shallower than at its softest

# The slow release: less deep than the attack.
RELEASE_DEEPEST = 0.3
RELEASE_SECONDS = (0.15, 1.5)  # (the first is also how long a note takes to come down to a dip the next one begins with)
RELEASE_OF_NOTE = 0.4
RELEASE_LENGTHS = (0.5, 1.5)
RELEASE_JOINED = 0.5  # a note that is followed at once takes this much at most,
RELEASE_JOINED_LENGTHS = (1.0, 2.5)  # none of it when it is as short as the first of these, all of it from the second

# The fast side: how much of what the curve has is taken away at the fastest, and where it is looked for.
ATTACK_FILLED = 0.8  # of what a note begins below the highest point of its first ATTACK_WINDOW seconds
ATTACK_WINDOW = 0.8  # (a note that follows another: no more than half of it)
RELEASE_WINDOW = 1.0  # the highest point of a note's last second (no more than half of it) is where its fall begins
RELEASE_KEPT = 0.5  # at the fastest a note ends this much less low
FILL_JOIN = (0.4, 0.4)  # what was added to one note is carried into its neighbour over this many seconds, or this much of it
REST = 0.5  # seconds of a rest over which what was done to the end of a note is let go, and to the next's beginning taken up


def _between(value, low: float, high: float):
    """0 at `low` and below, 1 at `high` and above, and smoothly from one to the other."""
    x = np.clip((np.asarray(value, dtype=float) - low) / (high - low), 0, 1)
    return x * x * (3 - 2 * x)


def _across(t: np.ndarray, close: float, start: float, ended: float, begins: float) -> np.ndarray:
    """Through a rest from `close` to `start`, at the moments `t`: from what the note before ended
    with to what the next begins with, and in a long rest nothing in between: the silence is the
    engine's own curve."""
    kept = 1 - np.minimum(_between(t - close, 0, REST), _between(start - t, 0, REST))
    return kept * np.interp(t, [close, start], [ended, begins])


def _events(spans: np.ndarray) -> np.ndarray:
    """The notes as beginnings, in order: (start, end), the notes of a chord as one that lasts
    as long as its longest."""
    events: list[list[float]] = []
    for start, end in spans[np.lexsort((spans[:, 1], spans[:, 0]))].tolist():
        if events and start - events[-1][0] <= TOGETHER:
            events[-1][1] = max(events[-1][1], end)
        else:
            events.append([start, max(end, start)])
    return np.array(events)


class _Flow:
    """What the notes of a line are to each other: for each beginning, what its attack and its
    release can be told from."""

    def __init__(self, spans: np.ndarray):
        events = _events(spans)
        self.start, own_end = events[:, 0], events[:, 1]
        following = np.append(self.start[1:], np.inf)
        self.close = np.minimum(own_end, following)  # where the note's own time ends: its end, or the next beginning
        self.span = self.close - self.start
        reach = np.maximum.accumulate(own_end)  # how far the notes up to this one sound
        before = np.concatenate([[-np.inf], reach[:-1]])
        self.rest_before = self.start - before  # (negative: the notes before still sound)
        self.rest_after = following - reach
        # Whether the note follows the one before without a rest: then the two share the place they meet at.
        self.joined = self.rest_before <= JOINED
        # A beginning under which an earlier note sounds on; an end that a note sounds across (an
        # earlier one, or the note itself, which goes on while the next has begun).
        self.begins_under = before - self.start > HELD
        self.ends_under = np.maximum(before, own_end) - self.close > HELD
        self.span_before = np.concatenate([[np.inf], self.span[:-1]])

    def __len__(self) -> int:
        return len(self.start)


def _loudness(t: np.ndarray, curve: np.ndarray, flow: _Flow, bounds: np.ndarray) -> np.ndarray:
    """For each note where it stands between the line's soft (0) and loud (1): the middle 0.5
    for a line that does not move."""
    sounding = np.zeros(len(t), dtype=bool)
    for first, close in bounds:
        sounding[first:max(close, first + 1)] = True
    low, high = np.percentile(curve[sounding], [10, 90])
    if high - low < 0.02:
        return np.full(len(flow), 0.5)
    level = np.array([curve[first:max(close, first + 1)].mean() for first, close in bounds])
    return np.clip((level - low) / (high - low), 0, 1)


def _dips(t: np.ndarray, curve: np.ndarray, flow: _Flow, bounds: np.ndarray, attack: float, release: float) -> np.ndarray:
    """For each moment by how much of its value the curve is lowered (0: not at all)."""
    slow_attack, slow_release = max(0.0, attack - NEUTRAL) / (1 - NEUTRAL), max(0.0, release - NEUTRAL) / (1 - NEUTRAL)
    n = len(flow)

    # How much of the attack each note takes: by its length, by what came before it, by how loud it is.
    after_rest = _between(flow.rest_before, JOINED, PHRASE_REST)
    arrived = ARRIVED + (1 - ARRIVED) * _between(flow.span_before, *ARRIVED_FROM)
    takes = _between(flow.span, *ATTACK_LENGTHS) * (after_rest + (1 - after_rest) * ATTACK_JOINED * arrived)
    takes = takes * np.where(flow.begins_under, UNDER, 1.0) * (1 - LOUD_KEEPS * _loudness(t, curve, flow, bounds))
    begins = slow_attack * ATTACK_DEEPEST * takes

    # ... and of the release: by its length and by whether a rest follows.
    before_rest = _between(flow.rest_after, JOINED, PHRASE_REST)
    gives = _between(flow.span, *RELEASE_LENGTHS) * (
        before_rest + (1 - before_rest) * RELEASE_JOINED * _between(flow.span, *RELEASE_JOINED_LENGTHS))
    ends = slow_release * RELEASE_DEEPEST * gives * np.where(flow.ends_under, UNDER, 1.0)

    # Where a note follows another, both are at the deeper of the two where they meet.
    own_begin, own_end = begins.copy(), ends.copy()
    for k in range(1, n):
        if flow.joined[k]:
            begins[k] = ends[k - 1] = max(begins[k], ends[k - 1])

    rise = np.minimum(ATTACK_SECONDS[0] + slow_attack * (ATTACK_SECONDS[1] - ATTACK_SECONDS[0]), ATTACK_OF_NOTE * flow.span)
    # (a note comes down to a deep beginning of the next over a longer time than to a shallow one)
    down = np.maximum(RELEASE_SECONDS[0] + slow_release * (RELEASE_SECONDS[1] - RELEASE_SECONDS[0]),
                      RELEASE_SECONDS[0] * (1 + 2 * ends / ATTACK_DEEPEST))
    fall = np.minimum(down, RELEASE_OF_NOTE * flow.span)
    # A short note takes on what its neighbours are at where it meets them, and passes from the one
    # to the other: it does not pop up between two dips.
    passed = 1 - _between(flow.span, *ATTACK_LENGTHS)
    from_before, from_after = passed * (begins - own_begin), passed * (ends - own_end)

    dip = np.zeros(len(t))
    dip[:bounds[0][0]] = begins[0]
    for k, (first, close) in enumerate(bounds):
        inside = t[first:close]
        if len(inside):
            x = np.clip((inside - flow.start[k]) / max(rise[k], 1e-9), 0, 1)
            y = np.clip((inside - (flow.close[k] - fall[k])) / max(fall[k], 1e-9), 0, 1)
            through = (np.interp(inside, [flow.start[k], flow.close[k]], [from_before[k], from_after[k]])
                       if flow.span[k] > 0 else from_before[k])
            # Up: at once, and slower as it arrives. Down: gently at both ends.
            dip[first:close] = np.maximum.reduce([begins[k] * (1 - x) ** 2 * (1 + x), ends[k] * y * y * (3 - 2 * y),
                                                  through])
        if k + 1 == n:
            dip[close:] = ends[k]
        elif bounds[k + 1][0] > close:  # the rest: from where this note ended to where the next begins
            rest = slice(close, bounds[k + 1][0])
            dip[rest] = _across(t[rest], flow.close[k], flow.start[k + 1], ends[k], begins[k + 1])
    return dip


def _fills(t: np.ndarray, curve: np.ndarray, flow: _Flow, bounds: np.ndarray, attack: float, release: float) -> np.ndarray:
    """For each moment what is added to the curve (0: nothing)."""
    fast_attack, fast_release = max(0.0, NEUTRAL - attack) / NEUTRAL, max(0.0, NEUTRAL - release) / NEUTRAL
    n = len(flow)
    fill = np.zeros(len(t))
    begins, ends = np.zeros(n), np.zeros(n)
    for k, (first, close) in enumerate(bounds):
        if close <= first:
            continue
        if fast_release:
            # From the highest point of the note's last stretch on: held near it, the fall left for the very end.
            window = min(RELEASE_WINDOW, 0.5 * flow.span[k])
            since = min(int(np.searchsorted(t, flow.close[k] - window)), close - 1)
            top = since + len(curve[since:close]) - 1 - int(np.argmax(curve[since:close][::-1]))  # the last of the highest
            if close - 1 > top:
                x = (t[top:close] - t[top]) / (t[close - 1] - t[top])
                added = fast_release * (1 - (1 - RELEASE_KEPT) * x * x) * (curve[top] - curve[top:close])
                fill[top:close] = np.maximum(fill[top:close], added)
                ends[k] = added[-1]
        if fast_attack:
            # Up to the highest point of the note's first stretch: begun nearer to it. A note after a
            # rest looks as far as the window goes, into the notes that follow: a phrase of quick
            # notes swells in over several of them.
            window = ATTACK_WINDOW if not flow.joined[k] else min(ATTACK_WINDOW, 0.5 * flow.span[k])
            until = max(int(np.searchsorted(t, flow.start[k] + window, side="right")), first + 1)
            top = first + int(np.argmax(curve[first:until]))
            added = fast_attack * ATTACK_FILLED * (curve[top] - curve[first:top + 1])
            fill[first:top + 1] = np.maximum(fill[first:top + 1], added)
            begins[k] = added[0]
    # Across the places notes meet at, and across the rests, what was added goes over evenly.
    fill[:bounds[0][0]] = begins[0]
    for k, (first, close) in enumerate(bounds):
        if k + 1 == n:
            fill[close:] = ends[k]
            break
        onset = bounds[k + 1][0]
        if flow.joined[k + 1]:
            # The valley the two notes meet in is filled from both sides: the note before comes up
            # to where the next begins, the next goes on from where the one before ended.
            both = max(ends[k], begins[k + 1])
            width = [max(min(FILL_JOIN[0], FILL_JOIN[1] * span), 1e-9) for span in (flow.span[k], flow.span[k + 1])]
            fill[first:close] = np.maximum(fill[first:close], both * (1 - _between(flow.close[k] - t[first:close], 0, width[0])))
            after = slice(onset, bounds[k + 1][1])
            fill[after] = np.maximum(fill[after], both * (1 - _between(t[after] - flow.start[k + 1], 0, width[1])))
            fill[close:onset] = both
        elif onset > close:
            fill[close:onset] = _across(t[close:onset], flow.close[k], flow.start[k + 1], ends[k], begins[k + 1])
    return fill


def shaped(t: np.ndarray, curve: np.ndarray, spans: np.ndarray | None, attack: float = NEUTRAL,
           release: float = NEUTRAL) -> np.ndarray:
    """The combined curve of a track (0..1, at the seconds `t`) with its notes begun and ended as
    `attack` and `release` say (each 0..1: fast to slow; 0.5: as it is).

    `spans`: (start, end) in seconds of the track's notes, in any order (None, or none: the curve
    is returned as it is).
    """
    for name, value in (("attack", attack), ("release", release)):
        if not 0 <= value <= 1:  # (a NaN is not between them either)
            raise ValueError(f"{value!r} is not a value of the {name} (0, fast, to 1, slow)")
    if (attack == NEUTRAL and release == NEUTRAL) or spans is None or len(spans) == 0 or len(curve) < 2:
        return curve
    flow = _Flow(np.asarray(spans, dtype=float).reshape(-1, 2))
    # For each note the samples that are its own: from its beginning to where its time ends.
    bounds = np.column_stack([np.searchsorted(t, flow.start), np.searchsorted(t, flow.close)])
    out = curve
    if attack < NEUTRAL or release < NEUTRAL:
        out = out + _fills(t, curve, flow, bounds, attack, release)
    if attack > NEUTRAL or release > NEUTRAL:
        out = out * (1 - _dips(t, curve, flow, bounds, attack, release))
    return np.clip(out, 0, 1)
