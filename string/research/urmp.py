"""URMP as evidence for the engine: real playing, one player to a part, each recorded apart.

URMP is the University of Rochester Multi-modal Music Performance dataset (Li, Liu, Dinesh, Duan,
Sharma, "Creating a multi-track classical music performance dataset for multi-modal music analysis:
Challenges, insights, and applications", IEEE Transactions on Multimedia, 2018; CC0 as Dryad keeps
it). 44 short pieces for two to five players; for every player the recording, the pitch every
10 ms and the notes as they were played (when, which pitch, how long), and the score as MIDI.

Dryad does not let a program download it: the archive (Dataset.tar.gz, 12.1 GB) is fetched in a
browser and put into data/urmp/. This module takes out of it what is used (the pitch curves and
notes of every player, the scores, and the recordings of the strings: about 1 GB) and reads it:

    uv run python urmp.py            takes what is used out of the archive into data/urmp/extracted/

and has what is measured in it: the vibrato of a note from its pitch curve (vibrato_of), and
which played note is which note of the score (match). urmp_vibrato.py and urmp_dynamics.py use it.
"""

import io
import re
import shutil
import sys
import tarfile
from dataclasses import dataclass, field, replace
from pathlib import Path

import mido
import numpy as np

from string_emotizer.midi_io import Document, parse_midi
from string_emotizer.project import ProjectState, default_state

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "data" / "urmp" / "Dataset.tar.gz"
FOLDER = HERE / "data" / "urmp" / "extracted"

FAMILY = {"vn": "violin", "va": "viola", "vc": "cello", "db": "bass"}  # URMP's names of the strings

# What is taken out of the archive, and nothing else: a member is written only under the name
# these patterns give it (a piece's folder and a file in it), so no name can lead elsewhere.
_PIECE = r"\d\d_[A-Za-z0-9]+(?:_[a-z]+)+"
_TAKEN = re.compile(
    rf"Dataset/({_PIECE})/("
    rf"(?:F0s|Notes)_\d+_[a-z]+_\d\d_[A-Za-z0-9]+\.txt"                              # every player's pitch curve and notes
    rf"|AuSep_\d+_(?:{'|'.join(FAMILY)})_\d\d_[A-Za-z0-9]+\.wav"                      # the strings' recordings
    rf"|Sco_{_PIECE}\.mid)"                                                           # the score
)
_NAMED = re.compile(r"(F0s|Notes|AuSep)_(\d+)_([a-z]+)_\d\d_[A-Za-z0-9]+\.(?:txt|wav)")


def wanted(member: str) -> str | None:
    """Where a member of the archive goes under the folder of what is taken out, or None: not taken."""
    found = _TAKEN.fullmatch(member)
    return f"{found.group(1)}/{found.group(2)}" if found else None


def named(file: str) -> tuple[str, int, str] | None:
    """What a file of a track is: its kind (F0s, Notes, AuSep), the track's number, its instrument."""
    found = _NAMED.fullmatch(file)
    return (found.group(1), int(found.group(2)), found.group(3)) if found else None


def extract(archive: Path = ARCHIVE, out: Path = FOLDER) -> int:
    """Takes what is used out of the archive (read once from its beginning to its end: some minutes).
    Returns how many files were written."""
    taken = 0
    with tarfile.open(archive, "r|gz") as tar:
        for member in tar:
            target = wanted(member.name) if member.isfile() else None
            if target is None:
                continue
            path = out / target
            path.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(member) as source, open(path, "wb") as sink:
                shutil.copyfileobj(source, sink, 1 << 20)
            taken += 1
    return taken


# --- what was taken out, read ---------------------------------------------------------------------

@dataclass
class Played:
    """A track as it was played."""
    piece: str  # the piece's folder: 01_Jupiter_vn_vc
    number: int  # the track's number in the piece, from 1, in the score's order
    instrument: str  # URMP's name: vn, va, vc, db, fl, ...
    onsets: np.ndarray  # the notes: when each began, seconds
    lengths: np.ndarray  # how long each was, seconds
    hertz: np.ndarray  # its pitch
    t: np.ndarray  # the pitch curve: the middle of each frame, seconds
    f0: np.ndarray  # and the pitch there in hertz (0: nothing sounds)
    wav: Path | None = None  # the recording (strings only)

    @property
    def family(self) -> str | None:
        return FAMILY.get(self.instrument)

    @property
    def pitches(self) -> np.ndarray:
        return np.array([pitch_number(hz) for hz in self.hertz], dtype=int)


@dataclass
class Piece:
    name: str
    score: Path
    tracks: list[Played] = field(default_factory=list)

    @property
    def strings(self) -> list[Played]:
        return [track for track in self.tracks if track.family]


def _table(path: Path, columns: int) -> np.ndarray:
    values = np.loadtxt(path, ndmin=2)
    return values.reshape(-1, columns) if values.size else np.zeros((0, columns))


def pieces(folder: Path = FOLDER) -> list[Piece]:
    """The pieces that were taken out, each with its tracks in the score's order."""
    found = []
    for at in sorted(path for path in folder.iterdir() if path.is_dir()):
        scores = sorted(at.glob("Sco_*.mid"))
        if not scores:
            continue
        piece = Piece(at.name, scores[0])
        files = {named(path.name): path for path in at.iterdir() if named(path.name)}
        for (kind, number, instrument), path in sorted(files.items(), key=lambda item: item[0][1]):
            if kind != "Notes":
                continue
            notes = _table(path, 3)
            curve = _table(files[("F0s", number, instrument)], 2)
            piece.tracks.append(Played(at.name, number, instrument, notes[:, 0], notes[:, 2], notes[:, 1],
                                       curve[:, 0], curve[:, 1], files.get(("AuSep", number, instrument))))
        found.append(piece)
    return found


def different(found: list[Piece]) -> list[tuple[int, Piece, Played]]:
    """(index of the piece, piece, track) for every string track, a recording once: URMP uses
    some recordings in two or three pieces (a quartet, and the same quartet with a saxophone in
    the cello's place). The first piece a recording is in is the one kept."""
    seen, kept = set(), []
    for index, piece in enumerate(found):
        for track in piece.strings:
            key = (np.round(track.onsets, 3).tobytes(), np.round(track.hertz, 1).tobytes())
            if key not in seen:
                seen.add(key)
                kept.append((index, piece, track))
    return kept


# --- pitches --------------------------------------------------------------------------------------

def pitch_number(hertz: float) -> int:
    """The MIDI number of the note nearest to a pitch."""
    return int(round(69 + 12 * np.log2(hertz / 440.0)))


def cents_from(hertz, reference):
    """How far a pitch is above another, in cents."""
    return 1200 * np.log2(np.asarray(hertz, dtype=float) / reference)


# --- the vibrato of a note ------------------------------------------------------------------------
#
# A vibrato is found in a note's pitch curve by its turning points: where the pitch stops rising
# and begins to fall, and the other way. Between two of them lies half a cycle; half the pitch's
# way between them is the depth there (cents either way), and its time says the rate. A vibrato is
# three or more half cycles in a row whose time and depth are a vibrato's. This follows a vibrato
# from one half cycle to the next (so when it begins and how it grows can be told), and a slide
# into a note or a single wobble is none.

RATES = (3.8, 9.0)  # hertz: slower or faster than this is no vibrato (strings play 5 to 7)
LEAST_DEPTH = 5.0  # cents either way: below this a half cycle is the unrest of a held pitch
DEEPEST = 120.0  # cents either way: above this it is a trill or a slide
LEAST_TURN = 6.0  # cents: a turning point that the pitch leaves by less than this is not one
IN_A_ROW = 3  # half cycles
BRIDGED = 0.05  # seconds without a pitch that are bridged
SHORTEST = 0.2  # seconds: in a shorter note no vibrato can be told


@dataclass
class Vibrato:
    has: bool = False
    depth: float = 0.0  # cents either way: the middle of its half cycles
    rate: float = 0.0  # hertz
    delay: float = 0.0  # seconds from the note's start to where it begins
    covered: float = 0.0  # the part of the note it lasts, 0..1
    # Times in the note and the depth there, to be joined by straight lines: the depth of every
    # half cycle at its middle, held from where the vibrato begins to its last turning point, 0
    # before, after, and between two stretches of vibrato.
    along: tuple[np.ndarray, np.ndarray] = (np.zeros(0), np.zeros(0))


def _bridged(t: np.ndarray, cents: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
    """The curve in stretches that have a pitch throughout; a gap of BRIDGED seconds or less is
    filled with a straight line."""
    known = np.isfinite(cents)
    if not known.any():
        return []
    stretches, at = [], np.flatnonzero(known)
    breaks = np.flatnonzero(np.diff(t[at]) > BRIDGED + 1e-9)
    for first, last in zip(np.concatenate([[0], breaks + 1]), np.concatenate([breaks, [len(at) - 1]])):
        inside = slice(at[first], at[last] + 1)
        stretch_t, stretch = t[inside], cents[inside].copy()
        missing = ~np.isfinite(stretch)
        stretch[missing] = np.interp(stretch_t[missing], stretch_t[~missing], stretch[~missing])
        stretches.append((stretch_t, stretch))
    return stretches


def _turns(t: np.ndarray, cents: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The turning points of a curve: their times and the pitch there. Those the pitch leaves by
    less than LEAST_TURN are taken out, the smallest first."""
    rising = np.sign(np.diff(cents))
    for i in range(1, len(rising)):  # a flat step goes on as the one before
        if rising[i] == 0:
            rising[i] = rising[i - 1]
    at = list(np.flatnonzero(rising[1:] * rising[:-1] < 0) + 1)
    while len(at) >= 2:
        steps = np.abs(np.diff(cents[at]))
        smallest = int(np.argmin(steps))
        if steps[smallest] >= LEAST_TURN:
            break
        del at[smallest:smallest + 2]  # the two ends of the smallest step: what is left still alternates
    at = np.array(at, dtype=int)
    if len(at) == 0:
        return np.zeros(0), np.zeros(0)
    # between the frames: a parabola through the turning frame and its two neighbours
    before, here, after = cents[at - 1], cents[at], cents[at + 1]
    bend = before - 2 * here + after
    shift = np.where(bend != 0, 0.5 * (before - after) / np.where(bend != 0, bend, 1), 0.0).clip(-0.5, 0.5)
    hop = float(np.median(np.diff(t)))
    return t[at] + shift * hop, here - 0.25 * (before - after) * shift


def vibrato_of(t: np.ndarray, cents: np.ndarray) -> Vibrato:
    """The vibrato of a note. `t`: seconds from the note's start; `cents`: its pitch from the
    note's own pitch (NaN where the tracker heard none)."""
    if len(t) < 2 or t[-1] - t[0] < SHORTEST:
        return Vibrato()
    hop = float(np.median(np.diff(t)))
    times, depths, rates, runs, halves = [], [], [], [], []
    for stretch_t, stretch in _bridged(t, np.asarray(cents, dtype=float)):
        if len(stretch) < 8:
            continue
        smooth = np.convolve(stretch, np.ones(3) / 3, mode="same")  # the tracker's unrest from frame to frame
        smooth[[0, -1]] = stretch[[0, -1]]
        at, pitch = _turns(stretch_t, smooth)
        if len(at) < IN_A_ROW + 1:
            continue
        half = np.diff(at)
        rate = 1 / (2 * half)
        # (the smoothing over three frames takes this much from a swing of that rate: given back)
        deep = np.abs(np.diff(pitch)) / 2 / ((1 + 2 * np.cos(2 * np.pi * rate * hop)) / 3).clip(0.5)
        good = (rate >= RATES[0]) & (rate <= RATES[1]) & (deep >= LEAST_DEPTH) & (deep <= DEEPEST)
        edges = np.flatnonzero(np.diff(np.concatenate([[0], good.astype(int), [0]])))
        for first, last in zip(edges[::2], edges[1::2]):  # the half cycles first .. last - 1 are good
            if last - first < IN_A_ROW:
                continue
            # (the swing leaves the middle a quarter of a cycle before its first turning point)
            begins, ends = max(float(t[0]), at[first] - half[first] / 2), float(at[last])
            times.extend([begins - 1e-6, begins, *((at[first:last] + at[first + 1:last + 1]) / 2), ends, ends + 1e-6])
            depths.extend([0.0, deep[first], *deep[first:last], deep[last - 1], 0.0])
            halves.extend(deep[first:last])
            rates.extend(rate[first:last])
            runs.append((begins, ends))
    if not runs:
        return Vibrato()
    order = np.argsort(times)
    times, depths = np.array(times)[order], np.array(depths)[order]
    lasted = sum(end - begin for begin, end in runs)
    return Vibrato(True, float(np.median(halves)), float(np.median(rates)), float(min(run[0] for run in runs) - t[0]),
                   float(min(1.0, lasted / (t[-1] - t[0] + hop))), (times - t[0], depths))


def cents_of_note(track: Played, i: int) -> tuple[np.ndarray, np.ndarray]:
    """Note i of a track as vibrato_of takes it: the times from its start, and its pitch in cents
    from the note's pitch."""
    first, last = np.searchsorted(track.t, [track.onsets[i], track.onsets[i] + track.lengths[i]])
    f0 = track.f0[first:last]
    with np.errstate(divide="ignore", invalid="ignore"):
        cents = np.where(f0 > 0, cents_from(np.where(f0 > 0, f0, 1.0), track.hertz[i]), np.nan)
    return track.t[first:last] - track.onsets[i], cents


# --- the played notes against the score -----------------------------------------------------------

def match(score: list[int], played: list[int], band: int = 60) -> list[tuple[int, int]]:
    """Which played note is which note of the score: pairs (index in the score, index among the
    played), in order. The two rows of pitches are laid side by side so that as many as possible
    agree (a note played a semitone off is still that note); a note without a partner is left out."""
    n, m = len(score), len(played)
    wide = abs(n - m) + band
    worst = -10 ** 9
    best = np.full((n + 1, m + 1), worst, dtype=np.int64)
    best[0, :min(m, wide) + 1] = -np.arange(min(m, wide) + 1)
    for i in range(1, n + 1):
        low, high = max(1, i - wide), min(m, i + wide)
        if i <= wide:
            best[i, 0] = -i
        for j in range(low, high + 1):
            apart = abs(score[i - 1] - played[j - 1])
            pair = best[i - 1, j - 1] + (2 if apart == 0 else 1 if apart == 1 else -3)
            best[i, j] = max(pair, best[i - 1, j] - 1, best[i, j - 1] - 1)
    pairs, i, j = [], n, m
    while i > 0 and j > 0:
        apart = abs(score[i - 1] - played[j - 1])
        if best[i, j] == best[i - 1, j - 1] + (2 if apart == 0 else 1 if apart == 1 else -3):
            if apart <= 1:
                pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif best[i, j] == best[i - 1, j] - 1:
            i -= 1
        else:
            j -= 1
    return pairs[::-1]


# --- a piece as the engine sees it ----------------------------------------------------------------

@dataclass
class Aligned:
    """A piece's score in the time it was played in: the notes, bars and tracks are the score's,
    the tempo is the players'."""
    doc: Document
    state: ProjectState  # the strings on (as the instruments URMP names, one player each), the others off
    ids: dict[int, str]  # URMP's track number -> the document's track id
    pairs: dict[int, list[tuple[int, int]]]  # per track: (index among the score's notes in the order of their ticks, index among the played)
    offset: float  # a time of the recording is this many seconds later than the document's


_STATE_NAME = {"vn": "vn1", "va": "va", "vc": "vc", "db": "cb"}
ANCHORS_APART = 1.0  # beats between two places where the tempo is fitted to the playing


def _in_order(notes) -> list:
    return sorted(notes, key=lambda note: (note.tick, note.pitch))


def aligned(piece: Piece) -> Aligned:
    """The score with a tempo that puts its notes where they were played. Played and written notes
    are paired track by track (match); about every ANCHORS_APART beats the tempo is set so that
    the notes there fall on their played times (finer than that, it would follow every note's
    own earliness and lateness, which is no tempo)."""
    data = piece.score.read_bytes()
    score = parse_midi(data)
    if len(score.tracks) != len(piece.tracks):
        raise ValueError(f"{piece.name}: the score has {len(score.tracks)} tracks with notes, {len(piece.tracks)} were played")
    pairs, heard = {}, {}
    for track, played in zip(score.tracks, piece.tracks):
        notes = _in_order(track.notes)
        pairs[played.number] = match([note.pitch for note in notes], played.pitches.tolist())
        for i, j in pairs[played.number]:
            heard.setdefault(notes[i].tick, []).append(played.onsets[j])
    # Where the tempo is fitted: ticks at which notes begin, the played time there (the middle of
    # the players'), going forward in time, no nearer to each other than ANCHORS_APART beats.
    ticks, seconds = [], []
    for tick in sorted(heard):
        when = float(np.median(heard[tick]))
        if ticks and (tick - ticks[-1] < ANCHORS_APART * score.ppq or when <= seconds[-1] + 0.02):
            continue
        ticks.append(tick)
        seconds.append(when)
    if len(ticks) < 2:
        raise ValueError(f"{piece.name}: too few notes of the score were found among the played ones")
    per_tick = np.diff(seconds) / np.diff(ticks)
    changes = [(0, per_tick[0])] + [(tick, each) for tick, each in zip(ticks[1:-1], per_tick[1:])]
    offset = seconds[0] - ticks[0] * per_tick[0]

    # The score as it is, but for its tempo.
    midi = mido.MidiFile(file=io.BytesIO(data))
    out = mido.MidiFile(type=1, ticks_per_beat=midi.ticks_per_beat)
    for number, track in enumerate(midi.tracks):
        at, events = 0, []
        for message in track:
            at += message.time
            if message.type not in ("set_tempo", "end_of_track"):
                events.append((at, 1, message))
        if number == 0:
            events += [(tick, 0, mido.MetaMessage("set_tempo", tempo=int(round(each * midi.ticks_per_beat * 1e6))))
                       for tick, each in changes]
        events.sort(key=lambda event: event[:2])
        made, last = mido.MidiTrack(), 0
        for tick, _, message in events:
            made.append(message.copy(time=tick - last))
            last = tick
        made.append(mido.MetaMessage("end_of_track", time=0))
        out.tracks.append(made)
    written = io.BytesIO()
    out.save(file=written)
    doc = parse_midi(written.getvalue())

    state = default_state(doc)
    tracks, violins = {}, 0
    for track, played in zip(doc.tracks, piece.tracks):
        was = state.tracks[track.id]
        if played.family is None:
            tracks[track.id] = replace(was, on=False)
            continue
        name = _STATE_NAME[played.instrument]
        if played.instrument == "vn":
            violins += 1
            name = "vn1" if violins == 1 else "vn2"
        tracks[track.id] = replace(was, on=True, removed=False, instrument=name, solo=True,
                                   use={"E": True, "M": True, "V": True}, freeze={"E": False, "M": False, "V": False})
    state = replace(state, tracks=tracks)
    return Aligned(doc, state, {played.number: track.id for track, played in zip(doc.tracks, piece.tracks)}, pairs, float(offset))


if __name__ == "__main__":
    if not ARCHIVE.exists():
        sys.exit(f"{ARCHIVE} is not there: fetch Dataset.tar.gz in a browser from "
                 "https://datadryad.org/dataset/doi:10.5061/dryad.ng3r749 and put it into that folder")
    count = extract()
    found = pieces()
    print(f"{count} files taken out into {FOLDER}; {len(found)} pieces, "
          f"{sum(len(piece.strings) for piece in found)} string tracks in {sum(1 for piece in found if piece.strings)} of them")
