"""Standard MIDI Files in and out.

`parse_midi` reads the bytes of a file into a Document: the tracks that have notes, each with its
notes and the controller events the file holds for it, and the file's tempo map. `write_midi`
gives the file back with the curves a render made put in place of the file's own, and everything
else as it came. Nothing here knows what the tracks are for.
"""

import io
from collections import defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Mapping

import mido

from .notes import aside
from .tempo import TempoMap, scaled

if TYPE_CHECKING:
    from .project import ProjectState

Event = tuple[int, int]  # (tick, value 0..127)


class UnsupportedMidi(ValueError):
    """The bytes are not a MIDI file this program can work on; the message says why."""


@dataclass(frozen=True)
class Note:
    tick: int
    dur: int
    pitch: int
    vel: int
    channel: int


@dataclass(frozen=True)
class Track:
    """A track that has notes. `id` names it in the file ("3": the file's fourth track chunk;
    "0:5": channel 6 of a format 0 file's one chunk); `number` counts the tracks with notes from 1,
    which is what a person sees. `cc` is what the file holds: controller number -> events."""

    id: str
    number: int
    name: str
    program: int | None
    channels: tuple[int, ...]
    notes: tuple[Note, ...]
    cc: Mapping[int, tuple[Event, ...]]
    # The places in `notes` of what is no music whatever the instrument: key switches, a note that
    # holds the place at the beginning (notes.py). They are in the file and are saved; nothing is
    # computed from them.
    aside: frozenset[int] = frozenset()


@dataclass(frozen=True)
class Document:
    ppq: int
    length: int  # the last tick of the longest track
    tempo: TempoMap
    time_sigs: tuple[tuple[int, int, int], ...]  # (tick, numerator, denominator), the first at tick 0
    tracks: tuple[Track, ...]


@dataclass
class _Voice:
    """What one channel of one track chunk holds."""

    notes: list[Note] = field(default_factory=list)
    cc: dict[int, list[Event]] = field(default_factory=lambda: defaultdict(list))
    program: int | None = None


def _read(data: bytes) -> mido.MidiFile:
    try:
        file = mido.MidiFile(file=io.BytesIO(data))
    except Exception as error:  # mido raises errors of several kinds for bytes it cannot read
        raise UnsupportedMidi(f"not a MIDI file that can be read ({error or type(error).__name__})") from error
    if file.type == 2:
        raise UnsupportedMidi("MIDI format 2 (a file of independent sequences) is not supported")
    if file.ticks_per_beat <= 0 or file.ticks_per_beat & 0x8000:
        raise UnsupportedMidi("SMPTE time division is not supported (the file counts time in frames, not in beats)")
    return file


def _text(raw: str) -> str:
    """A name as its writer meant it. mido reads text as Latin-1, which keeps the bytes; files
    written on a Korean Windows hold UTF-8 or CP949."""
    data = raw.encode("latin-1", errors="replace")
    for encoding in ("utf-8", "cp949"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    return raw


def parse_midi(data: bytes) -> Document:
    file = _read(data)
    tempos, signatures = [], []
    length = 0
    chunks = []  # for each track chunk: (its name or None, {channel: _Voice})

    for chunk in file.tracks:
        now = 0
        name = None
        voices: dict[int, _Voice] = defaultdict(_Voice)
        sounding = defaultdict(list)  # (channel, pitch) -> [(tick, velocity), ...], the earliest first
        for message in chunk:
            now += message.time
            kind = message.type
            if kind == "set_tempo":
                tempos.append((now, message.tempo))
            elif kind == "time_signature":
                signatures.append((now, message.numerator, message.denominator))
            elif kind == "track_name":
                if name is None:
                    name = _text(message.name).strip()
            elif kind == "note_on" and message.velocity > 0:
                sounding[(message.channel, message.note)].append((now, message.velocity))
            elif kind in ("note_off", "note_on"):
                begun = sounding[(message.channel, message.note)]
                if begun:  # of two of one pitch the one begun first ends first
                    start, velocity = begun.pop(0)
                    voices[message.channel].notes.append(Note(start, now - start, message.note, velocity, message.channel))
            elif kind == "control_change":
                voices[message.channel].cc[message.control].append((now, message.value))
            elif kind == "program_change":
                if voices[message.channel].program is None:
                    voices[message.channel].program = message.program
        for (channel, pitch), begun in sounding.items():  # a note left on ends with its track
            for start, velocity in begun:
                voices[channel].notes.append(Note(start, now - start, pitch, velocity, channel))
        length = max(length, now)
        chunks.append((name, voices))

    tracks = []
    for index, (name, voices) in enumerate(chunks):
        with_notes = sorted(channel for channel, voice in voices.items() if voice.notes)
        if not with_notes:
            continue
        if file.type == 0:  # one chunk for everything: each channel is a track
            for channel in with_notes:
                voice = voices[channel]
                label = f"{name} (ch {channel + 1})" if name else f"ch {channel + 1}"
                tracks.append(_track(f"0:{channel}", len(tracks) + 1, label, [voice], [channel], file.ticks_per_beat))
        else:
            tracks.append(_track(str(index), len(tracks) + 1, name or "", list(voices.values()), with_notes, file.ticks_per_beat))

    signature_at = {0: (4, 4)}
    for tick, numerator, denominator in sorted(signatures, key=lambda s: s[0]):
        signature_at[tick] = (numerator, denominator)
    return Document(
        ppq=file.ticks_per_beat,
        length=length,
        tempo=TempoMap.of(file.ticks_per_beat, tempos),
        time_sigs=tuple((tick, *signature) for tick, signature in sorted(signature_at.items())),
        tracks=tuple(tracks),
    )


def _track(id: str, number: int, name: str, voices: list[_Voice], channels: list[int], ppq: int) -> Track:
    notes = sorted((note for voice in voices for note in voice.notes), key=lambda n: (n.tick, n.channel, n.pitch))
    cc = defaultdict(list)
    for voice in voices:
        for number_, events in voice.cc.items():
            cc[number_].extend(events)
    program = next((voice.program for voice in voices if voice.notes and voice.program is not None), None)
    return Track(
        id=id,
        number=number,
        name=name,
        program=program,
        channels=tuple(channels),
        notes=tuple(notes),
        cc={number_: tuple(sorted(events, key=lambda e: e[0])) for number_, events in sorted(cc.items())},
        aside=aside(notes, ppq),
    )


def write_midi(original: bytes, state: "ProjectState") -> bytes:
    """The file with the rendered lanes written into it.

    Only a track that is on and not removed is touched, and of it only the lanes a render wrote:
    the file's events of that lane's controller number go, the lane's events come, on every
    channel the track's notes are on. Every other message of such a track keeps its place and
    its tick, and a track chunk that is not touched is given back byte for byte.

    A tempo that is set otherwise than the file says (state.bpm) is written too: every tempo
    event of the file in the same proportion, and one at the start of a file that names none
    there. Only the chunks that hold a tempo event are touched for it.
    """
    numbers = list(state.cc.values())
    shared = sorted({number for number in numbers if numbers.count(number) > 1})
    if shared:  # one controller cannot carry two curves
        raise ValueError(f"two attributes are set to controller {shared[0]}: they must have different numbers")
    file = _read(original)
    doc = parse_midi(original)
    changed: dict[int, mido.MidiTrack] = {}
    for track in doc.tracks:
        track_state = state.tracks.get(track.id)
        if track_state is None or track_state.removed or not track_state.on:
            continue
        curves: dict[int, list[Event]] = {}
        for attribute, lane in state.lanes[track.id].items():
            if lane.origin != "render":
                continue
            curves[state.cc[attribute]] = lane.events
        if not curves:
            continue
        if file.type == 0:  # the id is "0:<channel>": the one chunk, and of it this channel only
            index, only_channel = 0, track.channels[0]
        else:
            index, only_channel = int(track.id), None
        changed[index] = _with_curves(changed.get(index, file.tracks[index]), curves, track.channels, only_channel)
    tempo = doc.tempo.at_bpm(state.bpm)
    if tempo is not doc.tempo:
        was, becomes = doc.tempo.changes[0][1], tempo.changes[0][1]
        begins_with_one = False
        for index, track in enumerate(file.tracks):
            ticks = _tempo_ticks(track)
            if ticks:
                changed[index] = _with_tempo(changed.get(index, track), was, becomes)
                begins_with_one = begins_with_one or 0 in ticks
        if not begins_with_one:  # (it began at 120 because it said nothing: now it has to say)
            first = changed.get(0, file.tracks[0])
            changed[0] = mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=becomes, time=0), *first])
    if not changed:
        return original
    header, chunks, rest = _chunks(original)
    for index, track in changed.items():
        chunks[index] = _chunk_of(track)
    return header + b"".join(chunks) + rest


def _tempo_ticks(track: mido.MidiTrack) -> set[int]:
    """The ticks at which a track chunk names a tempo."""
    now, ticks = 0, set()
    for message in track:
        now += message.time
        if message.type == "set_tempo":
            ticks.add(now)
    return ticks


def _with_tempo(track: mido.MidiTrack, was: int, becomes: int) -> mido.MidiTrack:
    """A track chunk with its tempo events as they are when the file's first tempo `was` and
    `becomes` another; every message keeps its place and its tick."""
    return mido.MidiTrack(message.copy(tempo=scaled(message.tempo, was, becomes)) if message.type == "set_tempo" else message
                          for message in track)


def _chunks(data: bytes) -> tuple[bytes, list[bytes], bytes]:
    """A file as (its header chunk, the chunks after it each whole, whatever follows the last)."""
    size = 8 + int.from_bytes(data[4:8], "big")
    header, at, chunks = data[:size], size, []
    while at + 8 <= len(data):
        size = 8 + int.from_bytes(data[at + 4:at + 8], "big")
        chunks.append(data[at:at + size])
        at += size
    return header, chunks, data[at:]


def _chunk_of(track: mido.MidiTrack) -> bytes:
    """A track as the chunk a file holds it in."""
    file = mido.MidiFile(type=1)
    file.tracks.append(track)
    out = io.BytesIO()
    file.save(file=out)
    return out.getvalue()[14:]  # what follows the header chunk (eight bytes and its six)


def _with_curves(chunk: mido.MidiTrack, curves: dict[int, list[Event]], channels: tuple[int, ...],
                 only_channel: int | None) -> mido.MidiTrack:
    """A track chunk with the events of some controllers replaced by curves (number -> events)."""
    now, kept, end = 0, [], 0
    for message in chunk:
        now += message.time
        if message.type == "end_of_track":
            end = max(end, now)
        elif (message.type == "control_change" and message.control in curves
              and (only_channel is None or message.channel == only_channel)):
            pass  # the file's own events of a replaced controller
        else:
            kept.append((now, message))
    end = max(end, now)

    new = sorted(((tick, number, channel, value) for number, events in curves.items()
                  for tick, value in events for channel in channels), key=lambda event: event[0])
    merged, place = [], 0

    def put_new_up_to(tick, inclusive):
        nonlocal place
        while place < len(new) and (new[place][0] < tick or (inclusive and new[place][0] == tick)):
            at, number, channel, value = new[place]
            merged.append((at, mido.Message("control_change", channel=channel, control=number, value=value)))
            place += 1

    # A new event goes before the first note that begins at its tick, so that the value is set
    # when the note sounds, and after whatever else the file has at that tick.
    for tick, message in kept:
        put_new_up_to(tick, inclusive=message.type == "note_on" and message.velocity > 0)
        merged.append((tick, message))
    put_new_up_to(float("inf"), inclusive=False)

    end = max(end, merged[-1][0] if merged else 0)
    merged.append((end, mido.MetaMessage("end_of_track")))
    out, now = mido.MidiTrack(), 0
    for tick, message in merged:
        out.append(message.copy(time=tick - now))
        now = tick
    return out


def doc_to_json(doc: Document) -> dict:
    """The document as what JSON can hold, for the page: notes as [tick, length, pitch, velocity],
    and the places among them of what is no music (`aside`).
    The file's controller events are not in it (the page gets the three it shows as lanes)."""
    return {
        "ppq": doc.ppq,
        "length": doc.length,
        "seconds": float(doc.tempo.seconds(doc.length)),
        "tempo": [list(change) for change in doc.tempo.changes],
        "timeSigs": [list(signature) for signature in doc.time_sigs],
        "tracks": [{"id": track.id, "number": track.number, "name": track.name, "program": track.program,
                    "channels": list(track.channels),
                    "notes": [[note.tick, note.dur, note.pitch, note.vel] for note in track.notes],
                    "aside": sorted(track.aside)}
                   for track in doc.tracks],
    }
