"""The engine: what is meant for each track, from the notes of the tracks computed together.

Three things are put on top of each other for the dynamics:

- the shape of the line, moment by moment, from the model (model.py): where it swells and falls,
  how a note after a rest comes in, how a long note is shaped;
- the level and the width of that shape, by the voice's role (the melody stands higher and moves
  more than a held voice under it); the numbers are what composers used for those roles in the
  curves the model learned from;
- the arc of the whole piece (analysis.py): everybody is raised where the music is full and
  lowered where it is thin.

Where a difference is asked for between a single player and a section (the state's solo_contrast,
0..1), a player moves more than a section does; among sections more still, above them and as
the melody would be drawn whatever its role, and the sections give way while the player plays.
Sections among themselves are drawn as ever. The roles themselves are not changed by it.

The vibrato is rules, with the numbers of studies of string players: none on short notes, a
delayed onset that grows with the note's length, deeper where the line is louder, for the melody
more than for the voices under it, less in the contrabass.
"""

import numpy as np

from ..meter import bar_starts
from ..midi_io import Document
from ..project import ProjectState
from . import model, standin
from .analysis import FRAME_HZ, Context, Line, _box, analyse
from .features import FEATURES, LOWEST, ROLES, frame_features, phrases_of
from .intent import Intent
from .style import GENERAL, Style

GRID_HZ = 50  # the curves are handed over at this many samples a second
LEAD = 0.25  # seconds of curve before a track's first note (none after its last: a track does not grow)

# By role (main melody, sub melody, pad, bass): where a line stands, and how far its shape moves it
# (style.py says where the numbers are from; a style of one's own has others).
LEVEL = np.array(GENERAL.level)
RANGE = np.array(GENERAL.range)
ARC = 0.14  # how far the arc of the piece raises and lowers everybody

# A single player against a section, at the whole difference (solo_contrast 1); in between in proportion.
SOLO_WIDER, SOLO_WIDER_AMONG_SECTIONS = 0.30, 0.25  # a player's curve is this much wider; among sections this much more
SOLO_ABOVE = 0.06  # how far a player stands above where the role would, among sections
SOLO_LIVELIER = (0.5, 0.3)  # the model is asked for this much more travel and width for a player
LIVELIEST = (0.80, 0.30)  # ... up to what 95 of 100 of the curves it learned from have
SOLO_VIBRATO, SOLO_VIBRATO_AMONG_SECTIONS = 0.25, 0.15  # a player's vibrato is this much deeper; among sections this much more
SECTION_NARROWER, SECTION_BELOW, SECTION_LESS_VIBRATO = 0.25, 0.05, 0.15  # what sections give way by while a player plays

# Vibrato. The numbers are fitted to what string players do: the pitch curves of 45 recordings of
# single players (URMP; research/urmp_fit.py fits them, docs/render-research.md says what was
# found). What players do on the average of equal notes is what is drawn: where four of five
# vibrate, four fifths of the depth.
# A note of NO_VIBRATO seconds or fewer gets none, from VIBRATO_FULL its whole depth, evenly in between.
NO_VIBRATO, VIBRATO_FULL = 0.22, 0.55
VIBRATO_DELAY = 0.1  # seconds before it begins, on a note of DELAY_FULL seconds and more (less on shorter ones)
DELAY_FULL = 1.8
VIBRATO_RISE = (0.18, 0.12)  # seconds from its first third to the whole depth: this, and this much of the note's length
VIBRATO_RELEASE = 0.4  # seconds at the end of a note over which it eases
VIBRATO_AT_END = 0.15  # ... to this much of its depth
VIBRATO_BY_LEVEL = (0.46, 0.14)  # the depth where the line is softest, and what its loudest adds to it
VIBRATO_BY_REGISTER = 0.5  # this much wider an octave and a half above the middle of the instrument, and narrower below
VIBRATO_BY_ROLE = np.array([1.0, 0.95, 0.7, 0.9])  # (URMP has no pad: its number is as it was)
# (The bass: URMP's bass players vibrate on one long note in ten, and shallowly. They are few,
# so the number stands between what they do and what was assumed before, 0.6.)
VIBRATO_BY_FAMILY = {"violin": 1.0, "viola": 1.0, "cello": 0.9, "bass": 0.3}
VIBRATO_LAST_OF_PHRASE = 0.8
LOWEST_STRING = {"violin": 55, "viola": 48, "cello": 36, "bass": 28}  # played open: no finger on it, no vibrato
JOINED = 0.1  # notes with less than this many seconds between them are joined: the vibrato carries over
LEAST_VIBRATO = 0.08  # a depth below this is left out: a wisp on every short note is only a flutter of values


def shape_gain(folder=None) -> float:
    """By how much the model's curve is widened around its mean. A model that learned from many
    hands answers for all of them at once and moves less than any one of them did: its curve is
    set to the width of the drawn curves (within reason)."""
    standing = model.standing(folder)
    drawn, said = standing["drawn_high"] - standing["drawn_low"], standing["high"] - standing["low"]
    return float(np.clip(drawn / max(said, 0.05), 1.0, 2.0))


def beat_seconds_at(doc: Document, t: np.ndarray) -> np.ndarray:
    """The length of a quarter note at each of the times `t` (seconds): the tempo of the moment,
    which in a file of several movements is not the tempo it begins with."""
    ticks = np.array([tick for tick, _ in doc.tempo.changes])
    tempos = np.array([tempo for _, tempo in doc.tempo.changes]) / 1e6
    return tempos[np.clip(np.searchsorted(doc.tempo.seconds(ticks), t, side="right") - 1, 0, len(tempos) - 1)]


def _standing_out(line: Line, ctx: Context, contrast: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """What the difference between a player and a section does to a line, for each frame: (by how
    much its width is multiplied, what is added to its level, by how much its vibrato is
    multiplied, how far it is drawn as the melody would be whatever its role, 0..1). With no
    difference asked for: (1, 0, 1, 0)."""
    if line.solo:
        return (1 + contrast * (SOLO_WIDER + SOLO_WIDER_AMONG_SECTIONS * ctx.sections), contrast * SOLO_ABOVE * ctx.sections,
                1 + contrast * (SOLO_VIBRATO + SOLO_VIBRATO_AMONG_SECTIONS * ctx.sections), contrast * ctx.sections)
    return (1 - contrast * SECTION_NARROWER * ctx.solos, -contrast * SECTION_BELOW * ctx.solos,
            1 - contrast * SECTION_LESS_VIBRATO * ctx.solos, np.zeros(len(ctx.t)))


_STYLE_COLUMNS = [FEATURES.index("style_travel"), FEATURES.index("style_width")]


def _combined(ctx: Context, doc: Document, style: Style, contrast: float, folder) -> dict[str, np.ndarray]:
    """The combined dynamics curve of every track of a context, on the context's frames."""
    tracks = list(ctx.lines)
    bars, beat = bar_starts(doc), beat_seconds_at(doc, ctx.t)
    rows = [frame_features(line.starts, line.ends, line.pitches, family=line.family, role=ctx.roles[track],
                           length=ctx.length, bar_starts=bars, beat_seconds=beat, style=style.liveliness)[1]
            for track, line in ctx.lines.items()]
    # A player's curve is a livelier one, not only a wider one: the model is asked a second time
    # for it, with more travel and width (it then shapes the single notes more).
    livelier = {}
    if contrast:
        lively = [max(usual, min(usual * (1 + contrast * more), most))
                  for usual, more, most in zip(style.liveliness, SOLO_LIVELIER, LIVELIEST)]
        for place, track in enumerate(tracks):
            if ctx.lines[track].solo:
                livelier[track] = len(rows)
                rows.append(rows[place].copy())
                rows[-1][:, _STYLE_COLUMNS] = lively
    middle, gain = model.standing(folder)["mean"], shape_gain(folder)
    levels, ranges = np.array(style.level), np.array(style.range)
    shapes = model.shapes(rows, folder)  # the model runs once for all the tracks
    combined = {}
    for place, track in enumerate(tracks):
        role = ctx.roles[track]
        level = _box(levels[role], 1.0)  # a change of role is a turn, not a step
        width = _box(ranges[role], 1.0)
        moved = shapes[place] - middle
        if contrast:
            # What the difference changes turns about the line's own middle, so that a player who
            # moves more is not also softer or louder for it; standing above is said apart.
            on = rows[place][:, 0] > 0
            own = shapes[place][on].mean() if on.any() else middle
            shape = shapes[place]
            if track in livelier:
                shape = shapes[livelier[track]]
                shape = shape - (shape[on].mean() if on.any() else own) + own
            wider, above, _, as_melody = _standing_out(ctx.lines[track], ctx, contrast)
            level = level + as_melody * (levels[0] - level) + above
            width = width + as_melody * (ranges[0] - width)
            moved = (shape - middle) + (wider - 1) * (shape - own)
        combined[track] = np.clip(level + ARC * ctx.arc + width * moved * gain, 0, 1)
    return combined


def _vibrato(t: np.ndarray, line: Line, ctx: Context, level: np.ndarray, style: Style = GENERAL,
             contrast: float = 0.0) -> np.ndarray:
    """The vibrato depth on the grid `t`. `level` is the track's combined curve on ctx.t: a note
    is given more vibrato where the line is louder."""
    depth = np.zeros(len(t))
    phrase = phrases_of(line.starts, line.ends)
    last_of_phrase = np.append(phrase[1:] != phrase[:-1], True)
    lowest = LOWEST[line.family]
    _, _, more, as_melody = _standing_out(line, ctx, contrast) if contrast else (None, None, None, None)
    carried, carried_from = 0.0, -np.inf  # the depth the note before ended with, and when it ended
    for i, (start, end, pitch) in enumerate(zip(line.starts, line.ends, line.pitches)):
        length = end - start
        held_over = carried if start - carried_from < JOINED else 0.0
        if length <= NO_VIBRATO:
            carried = 0.0
            continue
        if pitch == LOWEST_STRING[line.family]:
            carried = 0.0
            continue
        grown = min(1.0, (length - NO_VIBRATO) / (VIBRATO_FULL - NO_VIBRATO))
        delay = style.vibrato_delay * VIBRATO_DELAY * min(1.0, (length - NO_VIBRATO) / (DELAY_FULL - NO_VIBRATO))
        # (a style's vibrato comes sooner or later as a whole; at once at the soonest)
        rise = max(0.02, style.vibrato_delay * (VIBRATO_RISE[0] + VIBRATO_RISE[1] * length))
        frame = min(int((start + end) / 2 * FRAME_HZ), len(level) - 1)
        begun = min(int(start * FRAME_HZ), len(level) - 1)
        role = ctx.roles[line.id][begun]
        register = 1 + VIBRATO_BY_REGISTER * np.clip((pitch - lowest - 18) / 18, -1, 1)  # wider higher up the instrument
        by_role = VIBRATO_BY_ROLE[role]
        if more is not None:
            by_role = (by_role + as_melody[begun] * (VIBRATO_BY_ROLE[0] - by_role)) * more[begun]
        target = ((VIBRATO_BY_LEVEL[0] + VIBRATO_BY_LEVEL[1] * level[frame]) * grown * by_role * VIBRATO_BY_FAMILY[line.family]
                  * register * (VIBRATO_LAST_OF_PHRASE if last_of_phrase[i] else 1.0) * style.vibrato_depth)
        first, last = np.searchsorted(t, [start, end])
        inside = t[first:last]
        # A note joined to the one before does not begin without vibrato: what the other ended
        # with carries over (no more than this note's own first third), and it grows sooner.
        begins_at = min(held_over, target / 3) / target if target > 0 else 0.0
        since = inside - start - (delay / 2 if held_over else delay)
        onset = np.where(since >= 0, 1 / 3 + 2 / 3 * np.clip(since / rise, 0, 1), begins_at)
        ease = VIBRATO_AT_END + (1 - VIBRATO_AT_END) * np.clip((end - inside) / VIBRATO_RELEASE, 0, 1)
        of_note = target * onset * ease
        if len(of_note) and of_note.max() >= LEAST_VIBRATO:
            depth[first:last] = np.maximum(depth[first:last], of_note)
            carried, carried_from = float(of_note[-1]), end
        else:
            carried = 0.0
    return np.clip(depth, 0, 1)


def _roles_said(ctx: Context, track: str, doc: Document) -> list[list]:
    """A track's roles as [[tick, role], ...]: each from its tick until the next."""
    roles = ctx.roles[track]
    changes = np.concatenate([[0], np.flatnonzero(np.diff(roles)) + 1])
    ticks = np.rint(doc.tempo.ticks(ctx.t[changes])).astype(int)
    said = []
    for tick, role in zip(ticks.tolist(), roles[changes].tolist()):
        if said and said[-1][0] == tick:
            said[-1][1] = ROLES[role]
        else:
            said.append([tick, ROLES[role]])
    return said


def intents(doc: Document, state: ProjectState, dynamics: list[str], vibrato: list[str],
            report: dict | None = None, style: Style = GENERAL) -> dict[str, Intent]:
    """An Intent for every track of the two groups. The dynamics of a track are computed from the
    tracks of `dynamics` alone, its vibrato from those of `vibrato` alone. A `report` that is given
    is told the roles the tracks were given (as the dynamics see them; a track that has only its
    vibrato computed, as the vibrato sees it) and which model drew ("general", or "personal").
    `style` is the numbers to draw by (style.py)."""
    if not model.available():
        return standin.intents(doc, state, dynamics, vibrato)
    # A model of one's own draws when the style has one that can be used; else the general one.
    folder = style.model if style.model is not None and model.available(style.model) else None
    contrast = state.solo_contrast
    if report is not None:
        report["model"] = "general" if folder is None else "personal"
    for_dynamics = analyse(doc, state, dynamics) if dynamics else None
    for_vibrato = for_dynamics if vibrato == dynamics else analyse(doc, state, vibrato) if vibrato else None
    if report is not None:
        report["roles"] = {id: _roles_said(for_dynamics if id in dynamics else for_vibrato, id, doc)
                           for id in [track.id for track in doc.tracks if track.id in dynamics or track.id in vibrato]}
    of_dynamics = _combined(for_dynamics, doc, style, contrast, folder) if dynamics else {}
    of_vibrato = (of_dynamics if for_vibrato is for_dynamics
                  else _combined(for_vibrato, doc, style, contrast, folder) if vibrato else {})
    made = {}
    for track in doc.tracks:
        id = track.id
        if id not in dynamics and id not in vibrato:
            continue
        line = (for_dynamics if id in dynamics else for_vibrato).lines[id]
        if len(line.starts) == 0:  # nothing but key switches: a single quiet value, so that the lane is not empty
            made[id] = Intent(np.zeros(1), np.full(1, style.level[1]) if id in dynamics else None,
                              np.zeros(1) if id in vibrato else None, np.zeros(1, dtype=bool))
            continue
        begin = max(0.0, line.starts.min() - LEAD)
        end = line.ends.max()
        t = begin + np.arange(int(np.floor((end - begin) * GRID_HZ + 1e-9)) + 1) / GRID_HZ
        sounding = np.zeros(len(t), dtype=bool)
        for start, stop in zip(line.starts, line.ends):
            first, last = np.searchsorted(t, [start, stop])
            sounding[first:max(last, first + 1)] = True
        combined = depth = None
        if id in dynamics:
            combined = np.interp(t, for_dynamics.t, of_dynamics[id])
        if id in vibrato:
            depth = _vibrato(t, line, for_vibrato, of_vibrato[id], style, contrast)
        made[id] = Intent(t, combined, depth, sounding, np.column_stack([line.starts, line.ends]))
    return made
