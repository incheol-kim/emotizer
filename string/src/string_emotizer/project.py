"""The state of a piece of work and its rules: which tracks and which of E, M and V are in use,
frozen, off or removed, the curves each track has (its lanes), and what a render writes.

E is expression (volume), M is modulation (the dynamic layer), V is vibrato. A lane holds the
events of one of them for one track, and says whether they are the file's or a render's.
"""

import dataclasses
from dataclasses import dataclass
from typing import Mapping, Sequence

from .instruments import assign_instruments, guess_solo, named_as_other
from .midi_io import Document, Event
from .tempo import BPM_RANGE

ATTRS = ("E", "M", "V")
DEFAULT_CC = {"E": 11, "M": 1, "V": 21}
# How strongly a render draws: a number from 0 (not at all: a level line, no vibrato) to 1 (extreme).
# Five strengths have names. Each stands where its factor (render/split.py: INTENSITY, by how much
# a curve is taken from its middle) is that share of the largest, in hundredths; so the number is,
# but for that rounding, in proportion to what is drawn. A name draws exactly what it always drew.
STRENGTHS = {"subtle": 0.21, "mild": 0.37, "normal": 0.53, "aggressive": 0.74, "extreme": 1.0}
INTENSITIES = tuple(STRENGTHS)


def strength(value, what: str = "a strength") -> float:
    """A strength as its number: one of the names, or a number from 0 to 1. Anything else is a
    ValueError that says so."""
    if isinstance(value, str) and value in STRENGTHS:
        return STRENGTHS[value]
    if type(value) in (int, float) and 0 <= value <= 1:  # (a NaN is not between them, and true is no number here)
        return float(value)
    raise ValueError(f"{value!r} is not {what} ({', '.join(STRENGTHS)}, or a number from 0 to 1)")


def strength_said(value) -> str:
    """A strength as it is said: by its name when it stands at one, else as its number."""
    number = strength(value)
    for name, place in STRENGTHS.items():
        if abs(number - place) < 1e-9:
            return name
    return f"{number:g}"
GENERIC = "generic"  # the library that is none in particular: controller values are written as they are meant
PERSONAL = ("off", "rule", "neural")  # whether a render follows the owner's own style, and which kind of it

# MIDI channel 10 (counted from 0 here): percussion in General MIDI.
_DRUM_CHANNEL = 9


@dataclass
class Lane:
    events: list[Event]
    origin: str  # "file": as the file has them; "render": written by a render (an empty one: cleared)


@dataclass
class TrackState:
    removed: bool  # taken out of the work altogether: not shown, not computed, saved as it came
    on: bool  # off: not computed, saved as it came
    instrument: str
    guessed: bool  # the instrument was not read from the track's name
    use: dict[str, bool]  # per attribute: part of the computation
    freeze: dict[str, bool]  # per attribute: a render computes as ever but does not write it
    solo: bool = False  # one player, not a section (it matters when solo_contrast is above 0)
    library: str = GENERIC  # the sample library this track's curves are written for (libraries.py)


@dataclass
class ProjectState:
    cc: dict[str, int]  # the controller number of each attribute
    intensity: float  # how strongly E and M are drawn: 0..1 (STRENGTHS names five of them)
    tracks: dict[str, TrackState]  # by track id, in the file's order
    lanes: dict[str, dict[str, Lane]]
    solo_contrast: float = 0.0  # 0..1: how differently a solo player is drawn from a section (0: no difference)
    personal: str = "off"  # one of PERSONAL
    # How deep the vibrato is drawn, apart from the strength of E and M: what suits a sample
    # library's dynamics need not suit its vibrato.
    vibrato_intensity: float = STRENGTHS["normal"]
    # How the notes are begun and ended, each 0 (fast) to 1 (slow); in the middle as the engine draws them.
    attack: float = 0.5
    release: float = 0.5
    # The tempo the piece begins at, in beats a minute, when it is not the file's (None: the
    # file's own). The file's changes of tempo follow in proportion (tempo.TempoMap.at_bpm). A
    # render computes with it (a note's length in seconds is what the engine draws by), and a
    # save writes it.
    bpm: float | None = None


def timed(doc: Document, state: ProjectState) -> Document:
    """The document at the tempo the state sets: the document itself when that is the file's own."""
    tempo = doc.tempo.at_bpm(state.bpm)
    return doc if tempo is doc.tempo else dataclasses.replace(doc, tempo=tempo)


def has_own_curve(events: Sequence[Event]) -> bool:
    """Whether a file's events of one controller are a curve somebody made: the value changes.
    A single value at the start of a track is what a DAW sets on export, not a curve to keep."""
    return len({value for _, value in events}) > 1


def default_state(doc: Document, cc: Mapping[str, int] | None = None) -> ProjectState:
    """A file as it is opened: every track on (but a percussion track, and one whose name says it
    is another instrument than a string), everything in use, and frozen what the file brings a
    curve for, so that a render does not write over it unasked.
    `cc` gives the controller numbers when they are not the usual ones: the lanes are what the
    file holds on those numbers."""
    instruments = assign_instruments(doc.tracks)
    solo = guess_solo(doc.tracks, instruments)
    cc = dict(cc or DEFAULT_CC)
    tracks, lanes = {}, {}
    for track in doc.tracks:
        instrument, from_name = instruments[track.id]
        own = {a: list(track.cc.get(cc[a], ())) for a in ATTRS}
        tracks[track.id] = TrackState(
            removed=False,
            on=track.channels != (_DRUM_CHANNEL,) and not named_as_other(track),
            instrument=instrument,
            guessed=not from_name,
            use={a: True for a in ATTRS},
            freeze={a: has_own_curve(own[a]) for a in ATTRS},
            solo=solo[track.id],
        )
        lanes[track.id] = {a: Lane(own[a], "file") for a in ATTRS}
    return ProjectState(cc=cc, intensity=STRENGTHS["normal"], tracks=tracks, lanes=lanes)


def groups(state: ProjectState) -> tuple[list[str], list[str]]:
    """The tracks a render computes together: (for the dynamics, for the vibrato).

    Dynamics are computed from the tracks that are on and use E or M, vibrato from those that are
    on and use V; what the other tracks play has no part in it.
    """
    active = [id for id, track in state.tracks.items() if track.on and not track.removed]
    dynamics = [id for id in active if state.tracks[id].use["E"] or state.tracks[id].use["M"]]
    vibrato = [id for id in active if state.tracks[id].use["V"]]
    return dynamics, vibrato


def apply_render(state: ProjectState, rendered: Mapping[str, Mapping[str, list[Event]]]) -> dict[str, dict[str, Lane]]:
    """The lanes after a render, the state left as it was.

    Of a track that is on: a frozen lane is passed by (the computation was the same, only the
    writing is left out), a lane in use takes what was computed, a lane not in use is cleared.
    A track that is off or removed keeps everything.
    """
    lanes = {}
    for id, track in state.tracks.items():
        if track.removed or not track.on:
            lanes[id] = dict(state.lanes[id])
            continue
        lanes[id] = {}
        for a in ATTRS:
            if track.freeze[a]:
                lanes[id][a] = state.lanes[id][a]
            elif track.use[a]:
                lanes[id][a] = Lane(list(rendered[id][a]), "render")
            else:
                lanes[id][a] = Lane([], "render")
    return lanes


def checked_cc(cc: Mapping[str, int]) -> dict[str, int]:
    """Controller numbers as they must be: one for each of E, M and V, 0..119 (120 to 127 are
    channel mode messages: 123 silences every note), no two the same."""
    if not isinstance(cc, Mapping) or set(cc) != set(ATTRS):
        raise ValueError("controller numbers are needed for E, M and V")
    for a in ATTRS:
        if not isinstance(cc[a], int) or isinstance(cc[a], bool) or not 0 <= cc[a] <= 119:
            raise ValueError(f"{cc[a]!r} is not a controller number that can carry a curve (0 to 119)")
    if len(set(cc.values())) != len(ATTRS):
        raise ValueError("two attributes have the same controller number: they must differ")
    return {a: cc[a] for a in ATTRS}


def retarget(doc: Document, state: ProjectState, cc: Mapping[str, int]) -> ProjectState:
    """The state after the controller numbers were changed, the state given left as it was.

    A lane that is still the file's shows what the file holds on the attribute's new number (and
    is frozen when that is a curve). A rendered lane stays: it will be saved under the new number.
    """
    cc = checked_cc(cc)
    by_id = {track.id: track for track in doc.tracks}
    tracks, lanes = {}, {}
    for id, track in state.tracks.items():
        tracks[id] = TrackState(track.removed, track.on, track.instrument, track.guessed, dict(track.use), dict(track.freeze),
                                track.solo, track.library)
        lanes[id] = {}
        for a in ATTRS:
            lane = state.lanes[id][a]
            if lane.origin == "file" and cc[a] != state.cc[a]:
                own = list(by_id[id].cc.get(cc[a], ()))
                lane = Lane(own, "file")
                tracks[id].freeze[a] = has_own_curve(own)
            lanes[id][a] = lane
    return ProjectState(cc=cc, intensity=state.intensity, tracks=tracks, lanes=lanes, solo_contrast=state.solo_contrast,
                        personal=state.personal, vibrato_intensity=state.vibrato_intensity,
                        attack=state.attack, release=state.release, bpm=state.bpm)


def state_to_json(state: ProjectState) -> dict:
    """The state as what JSON can hold (the page keeps it and sends it back with every request)."""
    return {
        "cc": dict(state.cc),
        "intensity": strength(state.intensity),
        "vibrato_intensity": strength(state.vibrato_intensity),
        "tracks": {id: {"removed": t.removed, "on": t.on, "instrument": t.instrument, "guessed": t.guessed,
                        "use": dict(t.use), "freeze": dict(t.freeze), "solo": t.solo, "library": t.library}
                   for id, t in state.tracks.items()},
        "lanes": lanes_to_json(state.lanes),
        "solo_contrast": state.solo_contrast,
        "personal": state.personal,
        "attack": state.attack,
        "release": state.release,
        "bpm": state.bpm,
    }


def lanes_to_json(lanes: Mapping[str, Mapping[str, Lane]]) -> dict:
    return {id: {a: {"events": [list(event) for event in lane.events], "origin": lane.origin} for a, lane in of_track.items()}
            for id, of_track in lanes.items()}


def state_from_json(data) -> ProjectState:
    """A state from what the page sent. Anything that is not a state is a ValueError that says what."""
    def flags(value, what):
        if not isinstance(value, dict) or set(value) != set(ATTRS) or not all(isinstance(v, bool) for v in value.values()):
            raise ValueError(f"{what} must say true or false for E, M and V")
        return {a: value[a] for a in ATTRS}

    try:
        cc = checked_cc(data["cc"])
        # (a strength is a number; a page from before it was one says a name, which is the number it stands at)
        intensity = strength(data["intensity"])
        # (a page from before the vibrato had a strength of its own says one strength: it meant it for everything)
        vibrato_intensity = strength(data.get("vibrato_intensity", data["intensity"]), "a strength of the vibrato")
        tracks = {}
        for id, t in data["tracks"].items():
            from .instruments import INSTRUMENTS
            if t["instrument"] not in INSTRUMENTS:
                raise ValueError(f"{t['instrument']!r} is not an instrument")
            if not all(isinstance(t[key], bool) for key in ("removed", "on", "guessed")) or not isinstance(t.get("solo", False), bool):
                raise ValueError(f"track {id}: removed, on, guessed and solo must be true or false")
            library = t.get("library", GENERIC)
            if not isinstance(library, str) or not library.strip():
                raise ValueError(f"track {id}: {library!r} is not the name of a library")
            tracks[id] = TrackState(t["removed"], t["on"], t["instrument"], t["guessed"],
                                    flags(t["use"], f"track {id}: use"), flags(t["freeze"], f"track {id}: freeze"),
                                    t.get("solo", False), library)
        # What a state of an earlier page does not say is as it was then: no difference, no style of one's own.
        contrast = data.get("solo_contrast", 0.0)
        if type(contrast) not in (int, float) or not 0 <= contrast <= 1:  # (a NaN is not between them either)
            raise ValueError(f"{contrast!r} is not a difference between solo and section (0 to 1)")
        envelope = {}
        for name in ("attack", "release"):  # (0.5: as the engine draws the notes, which is all an earlier page knew)
            envelope[name] = data.get(name, 0.5)
            if type(envelope[name]) not in (int, float) or not 0 <= envelope[name] <= 1:
                raise ValueError(f"{envelope[name]!r} is not a value of the {name} (0, fast, to 1, slow)")
            envelope[name] = float(envelope[name])
        bpm = data.get("bpm")  # (None, and a state of an earlier page: the file's own tempo)
        if bpm is not None:
            if type(bpm) not in (int, float) or not BPM_RANGE[0] <= bpm <= BPM_RANGE[1]:
                raise ValueError(f"{bpm!r} is not a tempo ({BPM_RANGE[0]:g} to {BPM_RANGE[1]:g} beats a minute)")
            bpm = float(bpm)
        personal = data.get("personal", "off")
        if personal not in PERSONAL:
            raise ValueError(f"{personal!r} is not a kind of personal style ({', '.join(PERSONAL)})")
        if set(data["lanes"]) != set(tracks):
            raise ValueError("the lanes are not those of the tracks")
        lanes = {}
        for id in tracks:
            of_track = data["lanes"][id]
            if set(of_track) != set(ATTRS):
                raise ValueError(f"track {id}: a lane is needed for E, M and V")
            lanes[id] = {}
            for a in ATTRS:
                lane = of_track[a]
                if lane["origin"] not in ("file", "render"):
                    raise ValueError(f"track {id} {a}: {lane['origin']!r} is not an origin")
                events = []
                for tick, value in lane["events"]:
                    if not (type(tick) is int and type(value) is int and 0 <= tick < 2 ** 31 and 0 <= value <= 127):
                        raise ValueError(f"track {id} {a}: ({tick!r}, {value!r}) is not an event")
                    events.append((tick, value))
                lanes[id][a] = Lane(events, lane["origin"])
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError(f"not a state: {type(error).__name__} {error}") from error
    return ProjectState(cc=cc, intensity=intensity, tracks=tracks, lanes=lanes, solo_contrast=float(contrast),
                        personal=personal, vibrato_intensity=vibrato_intensity, bpm=bpm, **envelope)
