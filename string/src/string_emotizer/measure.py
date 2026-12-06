"""How a sample library answers the three controllers, measured from its own sound.

The program writes a probe: a MIDI file of long notes, each played at another value of one
controller while the other two are held (probe_midi). The owner plays it through the library in
the DAW and exports the sound as a WAV file. `measure` finds the notes in the recording and says
what each controller did: how loud (E, M), how bright (M), how deep the vibrato (V). `tables_of`
turns that into a table for each controller, from the value that is meant to the value that is
written, such that the library answers evenly:

- E: what is written for a value sounds as loud as the usual law of MIDI volume makes that value
  (the square of value/127; it is also what the page's own playback does);
- M: half-way up the controller is half-way through what the library does with it (its loudness
  and its brightness, each from its softest to its loudest layer; of the loudness no more than
  the upper 30 dB count, so that a library that falls silent at the bottom is not measured by
  the hiss of its silence);
- V: half the value is half the depth.

A controller the library does not hear is left as it is. Nothing here knows of a particular library.
"""

import io
import struct
from dataclasses import dataclass
from pathlib import Path

import mido
import numpy as np

from .project import ATTRS

# The notes the probe plays, by the family of the instrument the library's patch is: low, middle, high.
PITCHES = {"violin": (62, 74, 86), "viola": (50, 62, 74), "cello": (38, 50, 62), "bass": (28, 38, 48)}
SWEPT = (1, 16, 32, 48, 64, 80, 96, 112, 127)  # the values E and M are played at
SWEPT_V = (0, 32, 64, 96, 127)  # and V
HELD = {"E": 127, "M": 96, "V": 0}  # where the other two stand while one is played through its values
NOTE, NOTE_V, GAP = 2.0, 3.0, 1.0  # seconds: a note, a note of the vibrato part, the silence between notes
LEAD = 1.0  # seconds of silence before the first note
MARK, MARKS = 0.3, 3  # the probe begins with three short notes, so that its beginning is found in a recording
SET_BEFORE = 0.5  # seconds before a note at which its controllers are set (before a mark: half a mark)
VELOCITY = 100
_PPQ, _BPM = 480, 120

HOP = 0.01  # seconds between two values of the loudness of a recording
_QUIET = 48  # an E below this may be too soft to be found in a recording: such notes do not help to place it
_LEAST = {"level": 2.0, "brightness": 0.2, "E": 3.0, "depth": 4.0, "tremor": 0.5}  # below these a controller "does nothing"
M_SPAN = 30.0  # decibels below M's loudest that count as dynamics; what is softer is on the way to silence
HEARD = 6.0  # decibels above the recording's own silence from which a note is taken to sound


class CannotMeasure(ValueError):
    """A recording that cannot be measured. `kind` says why: not_wav, silent, too_short,
    not_the_probe, other_notes (the probe of another instrument)."""

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail


@dataclass(frozen=True)
class Step:
    """A note of the probe: the controller it is for ("mark" for the notes at the beginning), the
    value that controller has, the note and when it sounds (seconds from the probe's beginning)."""

    attr: str
    value: int
    pitch: int
    start: float
    end: float


def plan(family: str) -> list[Step]:
    """The probe's notes in order: the marks, then M, E and V, each through its values on three notes."""
    low, middle, high = PITCHES[family]
    steps, now = [], LEAD
    for _ in range(MARKS):
        steps.append(Step("mark", 0, middle, now, now + MARK))
        now += 2 * MARK
    now += GAP
    for attr, values, length in (("M", SWEPT, NOTE), ("E", SWEPT, NOTE), ("V", SWEPT_V, NOTE_V)):
        for pitch in (low, middle, high):
            for value in values:
                steps.append(Step(attr, value, pitch, now, now + length))
                now += length + GAP
    return steps


def probe_midi(family: str, cc: dict[str, int]) -> bytes:
    """The probe for a patch of that family as a MIDI file, with the controller numbers given."""
    def tick(seconds: float) -> int:
        return round(seconds * _PPQ * _BPM / 60)

    events = [(0, 0, mido.MetaMessage("track_name", name=f"String Emotizer probe ({family})")),
              (0, 0, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(_BPM)))]
    events += [(0, 1, mido.Message("control_change", control=cc[a], value=HELD[a])) for a in ATTRS]
    for step in plan(family):
        values = {**HELD, step.attr: step.value} if step.attr in HELD else HELD
        before = MARK / 2 if step.attr == "mark" else SET_BEFORE
        events += [(tick(step.start - before), 1, mido.Message("control_change", control=cc[a], value=values[a])) for a in ATTRS]
        events.append((tick(step.start), 2, mido.Message("note_on", note=step.pitch, velocity=VELOCITY)))
        events.append((tick(step.end), 0, mido.Message("note_off", note=step.pitch, velocity=0)))
    track, now = mido.MidiTrack(), 0
    for at, _, message in sorted(events, key=lambda event: event[:2]):
        track.append(message.copy(time=at - now))
        now = at
    track.append(mido.MetaMessage("end_of_track", time=tick(GAP)))
    file = mido.MidiFile(type=1, ticks_per_beat=_PPQ)
    file.tracks.append(track)
    out = io.BytesIO()
    file.save(file=out)
    return out.getvalue()


def read_wav(path: Path) -> tuple[int, np.ndarray]:
    """(samples a second, the sound as one channel, -1..1) of a WAV file as a DAW exports it:
    integers of 8, 16, 24 or 32 bits or floats, any number of channels (their mean is taken)."""
    data = Path(path).read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise CannotMeasure("not_wav", Path(path).name)
    fmt = audio = None
    at = 12
    while at + 8 <= len(data):
        tag, size = data[at:at + 4], int.from_bytes(data[at + 4:at + 8], "little")
        if tag == b"data" and size in (0, 0xFFFFFFFF):  # written without its length: it runs to the end
            size = len(data) - at - 8
        body = data[at + 8:at + 8 + size]
        if tag == b"fmt ":
            fmt = body
        elif tag == b"data":
            audio = body
        at += 8 + size + (size & 1)
    if fmt is None or audio is None or len(fmt) < 16:
        raise CannotMeasure("not_wav", Path(path).name)
    kind, channels, rate, _, _, bits = struct.unpack("<HHIIHH", fmt[:16])
    if kind == 0xFFFE and len(fmt) >= 26:  # "extensible": the kind is said further on
        kind = struct.unpack("<H", fmt[24:26])[0]
    width = bits // 8
    if channels < 1 or rate < 8000 or (kind, bits) not in ((1, 8), (1, 16), (1, 24), (1, 32), (3, 32), (3, 64)):
        raise CannotMeasure("not_wav", f"{Path(path).name}: {bits} bit, kind {kind}")
    frames = len(audio) // (channels * width)
    audio = audio[:frames * channels * width]
    if kind == 3:
        values = np.frombuffer(audio, dtype=f"<f{width}").astype(float)
    elif bits == 8:
        values = (np.frombuffer(audio, dtype=np.uint8).astype(float) - 128) / 128
    elif bits == 24:
        bytes3 = np.frombuffer(audio, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        whole = bytes3[:, 0] | (bytes3[:, 1] << 8) | (bytes3[:, 2] << 16)
        values = ((whole ^ 0x800000) - 0x800000) / 2 ** 23
    else:
        values = np.frombuffer(audio, dtype=f"<i{width}").astype(float) / 2 ** (bits - 1)
    # (a float file can hold what is no number; one such sample must not spoil everything computed from the rest)
    values = np.nan_to_num(values, nan=0.0, posinf=0.0, neginf=0.0)
    return rate, values.reshape(frames, channels).mean(axis=1)


def _loudness(samples: np.ndarray, rate: int, hop: float = HOP) -> np.ndarray:
    """The loudness of a recording in decibels, a value every `hop` seconds."""
    count = int(len(samples) / (rate * hop))
    if count < 1:
        return np.zeros(0)
    edges = np.round(np.arange(count + 1) * rate * hop).astype(int)  # (a hop need not be a whole number of samples)
    power = np.add.reduceat(samples[:edges[-1]] ** 2, edges[:-1]) / np.diff(edges)
    return 10 * np.log10(power + 1e-12)


def _begins_at(loudness: np.ndarray, steps: list[Step]) -> float:
    """Where in a recording the probe begins, in seconds (negative: before the recording does):
    the place at which the loudness rises and falls most as the plan's notes and silences do.
    (How loud a note is and how long a room rings after it differ from library to library; that
    it is louder where a note is played than just before the next one does not.)"""
    top = np.percentile(loudness, 99) if len(loudness) else -120
    if not np.isfinite(top) or top < -80:
        raise CannotMeasure("silent")
    expected = np.zeros(int(steps[-1].end / HOP) + 1)  # 1: a note sounds, -1: silence, 0: not looked at
    expected[:int((LEAD - 0.15) / HOP)] = -1
    for step, after in zip(steps, [*steps[1:], None]):
        if step.attr != "E" or step.value >= _QUIET:
            expected[int((step.start + 0.15) / HOP):int((step.end - 0.05) / HOP)] = 1
        if after is not None and after.start - step.end >= GAP:
            expected[int((after.start - 0.3) / HOP):int((after.start - 0.03) / HOP)] = -1
    margin = int(3 / HOP)  # the recording may begin up to three seconds into the probe, or end as much before its end
    heard = np.clip(loudness, top - 45, top) - (top - 45)
    heard = np.concatenate([np.zeros(margin), heard, np.zeros(margin)])
    if len(heard) < len(expected):
        raise CannotMeasure("too_short", f"{len(loudness) * HOP:.0f} s of {steps[-1].end:.0f} s")
    # For every place the probe may begin at: how well what is heard goes with what is expected
    # (the correlation of the two over the moments that are looked at).
    looked = np.abs(expected)
    count, tilt = looked.sum(), expected.sum()
    with_plan = np.correlate(heard, expected, mode="valid")
    total = np.correlate(heard, looked, mode="valid")
    squares = np.correlate(heard ** 2, looked, mode="valid")
    spread = np.maximum(squares - total ** 2 / count, 1e-9) * (count - tilt ** 2 / count)
    fit = (with_plan - total * tilt / count) / np.sqrt(spread)
    best = int(fit.argmax())
    if fit[best] < 0.5:
        raise CannotMeasure("not_the_probe", f"fit {fit[best]:.2f}")
    return (best - margin) * HOP


def _in_band(values: np.ndarray, per_second: float, low: float = 3.5, high: float = 9.0, averaged: float = 0.0) -> float:
    """How far a series swings either way at the rate of a vibrato (between `low` and `high` hertz).
    `averaged`: the seconds each value of the series is a mean over; what that takes from a swing
    of the rate found is given back."""
    if len(values) < 16:
        return 0.0
    places = np.arange(len(values))
    values = values - np.polyval(np.polyfit(places, values, 1), places)
    power = np.abs(np.fft.rfft(values)) ** 2
    hertz = np.fft.rfftfreq(len(values), 1 / per_second)
    band = (hertz >= low) & (hertz <= high)
    if not band.any() or power[band].sum() <= 0:
        return 0.0
    swing = float(np.sqrt(2 * 2 * power[band].sum()) / len(values))
    rate = float((hertz[band] * power[band]).sum() / power[band].sum())
    return swing / max(float(np.sinc(rate * averaged)), 0.3)


def _repeats(samples: np.ndarray, lags: np.ndarray, starts: np.ndarray, frame: int) -> np.ndarray:
    """How well the sound repeats itself at each of the distances `lags`, in the stretch of `frame`
    samples that begins at each of `starts`: an array lags x starts."""
    found = np.empty((len(lags), len(starts)))
    for row, lag in enumerate(lags):
        summed = np.concatenate([[0.0], np.cumsum(samples[:len(samples) - lag] * samples[lag:])])
        found[row] = summed[starts + frame] - summed[starts]
    return found


def _best_lag(repeats: np.ndarray, lags: np.ndarray) -> np.ndarray:
    """For each stretch the distance at which it repeats best, between the whole samples."""
    peak = np.clip(repeats.argmax(axis=0), 1, len(lags) - 2)
    columns = np.arange(repeats.shape[1])
    before, at, after = repeats[peak - 1, columns], repeats[peak, columns], repeats[peak + 1, columns]
    bend = before - 2 * at + after
    return lags[peak] + np.where(bend < -1e-12, 0.5 * (before - after) / np.where(bend < -1e-12, bend, -1.0), 0.0)


def _pitch_swing(samples: np.ndarray, rate: int, hertz: float) -> float:
    """How many cents the pitch of a note swings either way at the rate of a vibrato. The pitch is
    followed 100 times a second by the distance at which the sound best repeats itself. First the
    note's own period is found (a library is not tuned to the cent); then the distance is looked
    for around a whole number of periods, long enough to tell a few cents apart and never so far
    that the next number of periods could be taken for it."""
    nominal = rate / hertz
    around = np.arange(int(nominal * 2 ** (-1.5 / 12)) - 1, int(nominal * 2 ** (1.5 / 12)) + 3)
    if len(samples) <= 4 * around[-1]:
        return 0.0
    whole_note = _repeats(samples, around, np.array([0]), len(samples) - around[-1])
    period = float(_best_lag(whole_note, around)[0])
    whole = max(1, int(np.ceil(250 / period)))
    centre = whole * period
    reach = min(centre * (2 ** (1.5 / 12) - 1), 0.45 * period)
    lags = np.arange(int(centre - reach) - 1, int(centre + reach) + 3)
    frame = max(int(0.05 * rate), int(3 * centre))
    starts = np.arange(0, len(samples) - frame - lags[-1], int(rate * HOP))
    if len(starts) < 16:
        return 0.0
    lag = _best_lag(_repeats(samples, lags, starts, frame), lags)
    return _in_band(1200 * np.log2(centre / lag), rate / int(rate * HOP), averaged=frame / rate)


def _brightness(samples: np.ndarray, rate: int, hertz: float) -> float:
    """How bright a note is: where the middle of its spectrum lies (by power, so that the hiss
    under a soft note does not count for much), in octaves above the note."""
    size = 4096 if len(samples) >= 8192 else max(256, len(samples) // 2)
    window = np.hanning(size)
    frames = [samples[at:at + size] * window for at in range(0, len(samples) - size + 1, size // 2)]
    power = (np.abs(np.fft.rfft(frames, axis=1)) ** 2).mean(axis=0)
    at = np.fft.rfftfreq(size, 1 / rate)
    heard = (at >= 0.7 * hertz) & (at <= min(12000, rate / 2))
    middle = (at[heard] * power[heard]).sum() / max(power[heard].sum(), 1e-30)
    return float(np.log2(max(middle, 1e-6) / hertz))


def _pitch_of(samples: np.ndarray, rate: int) -> float | None:
    """The pitch of a note in hertz, or None when none is found: the shortest distance at which
    the sound repeats itself about as well as at any (the note's period, not two or three of them)."""
    part = samples[:min(len(samples), int(0.4 * rate))]
    if len(part) < 1024:
        return None
    part = part - part.mean()
    spectrum = np.fft.rfft(part, 2 * len(part))
    repeats = np.fft.irfft(np.abs(spectrum) ** 2)[:len(part)]
    if repeats[0] <= 0:
        return None
    repeats = repeats / (repeats[0] * (1 - np.arange(len(part)) / len(part)))  # (fewer samples meet at a longer distance)
    first, last = int(rate / 2500), min(int(rate / 25), len(part) // 2)
    if last <= first + 2:
        return None
    strong = 0.85 * repeats[first:last].max()
    for lag in range(first + 1, last - 1):
        if repeats[lag] >= strong and repeats[lag] >= repeats[lag - 1] and repeats[lag] >= repeats[lag + 1]:
            return rate / lag
    return None


def measure(samples: np.ndarray, rate: int, family: str) -> dict:
    """What a recording of the probe says of the library, a controller each:

    E: {values, level (decibels below the level at 127, the mean of the three notes), heard, works}
    M: {values, level, brightness (octaves below the brightness at 127), heard, works}
    V: {values, depth (cents either way), tremor (decibels the loudness swings), works, by}
    `heard`: for each value whether the notes sounded at all (above the recording's own silence);
    `works`: whether the controller does anything that can be heard. `by` (V): "pitch" or
    "tremor", whichever shows the vibrato, or None.
    """
    samples = np.nan_to_num(np.asarray(samples, dtype=float), nan=0.0, posinf=0.0, neginf=0.0)
    steps = plan(family)
    begins = _begins_at(_loudness(samples, rate), steps)

    def level_of(first: float, last: float) -> float | None:
        part = samples[max(int((begins + first) * rate), 0):max(int((begins + last) * rate), 0)]
        return float(10 * np.log10((part ** 2).mean() + 1e-12)) if len(part) >= 0.05 * rate else None

    # The recording's own silence: the quietest of the moments just before a note (after a soft
    # note the room has rung out by then), and the moment before the probe when it is recorded.
    quiet = [level_of(after.start - 0.25, after.start - 0.05) for step, after in zip(steps, steps[1:]) if after.start - step.end >= GAP]
    quiet = [level for level in [*quiet, level_of(0.2, LEAD - 0.2)] if level is not None]
    silence = float(np.percentile(quiet, 10)) if quiet else -120.0

    found: dict[tuple[str, int], dict[int, dict]] = {}  # (controller, note) -> value -> what was measured
    for step in steps:
        if step.attr == "mark":
            continue
        long = step.attr == "V"
        first = int((begins + step.start + (1.2 if long else 0.7)) * rate)
        last = int((begins + step.end - (0.3 if long else 0.2)) * rate)
        part = samples[max(first, 0):max(last, 0)]
        if len(part) < 0.5 * rate:  # the recording ends before this note
            raise CannotMeasure("too_short", f"the note at {step.start:.0f} s is not in the recording")
        hertz = 440 * 2 ** ((step.pitch - 69) / 12)
        said = {"level": float(10 * np.log10((part ** 2).mean() + 1e-12))}
        said["heard"] = said["level"] > silence + HEARD
        if step.attr == "M":
            said["brightness"] = _brightness(part, rate, hertz)
            if step.value == SWEPT[-1]:
                said["hertz"] = _pitch_of(part, rate)
        if long:
            said["depth"] = _pitch_swing(part, rate, hertz)
            said["tremor"] = _in_band(_loudness(part, rate, 0.005), 200)
        found.setdefault((step.attr, step.pitch), {})[step.value] = said

    # The notes must be the ones this probe plays: the probes of the four instruments keep the
    # same time, and a recording of another one would be measured without a word.
    played = [(of_note[SWEPT[-1]]["hertz"], 440 * 2 ** ((pitch - 69) / 12)) for (a, pitch), of_note in found.items() if a == "M"]
    off = [abs(12 * np.log2(heard / meant)) > 2.5 for heard, meant in played if heard]
    if len(off) >= 2 and sum(off) >= 2:
        raise CannotMeasure("other_notes", family)

    # The brightness of a note that did not sound is the hiss's, not the library's: such a note
    # is given the brightness of the softest one of its pitch that did sound.
    for (a, _), of_note in found.items():
        if a == "M":
            sounding = [value for value in SWEPT if of_note[value]["heard"]]
            for value in SWEPT:
                if not of_note[value]["heard"] and sounding:
                    of_note[value]["brightness"] = of_note[sounding[0]]["brightness"]

    def mean_of(attr: str, what: str, values, against_top: bool) -> list[float]:
        notes = [of_note for (a, _), of_note in found.items() if a == attr]
        return [round(float(np.mean([of_note[v][what] - (of_note[values[-1]][what] if against_top else 0) for of_note in notes])), 2)
                for v in values]

    def heard_at(attr: str, values) -> list[bool]:
        return [all(of_note[v]["heard"] for (a, _), of_note in found.items() if a == attr) for v in values]

    e = {"values": list(SWEPT), "level": mean_of("E", "level", SWEPT, True), "heard": heard_at("E", SWEPT)}
    e["works"] = e["level"][-1] - min(e["level"]) >= _LEAST["E"]
    m = {"values": list(SWEPT), "level": mean_of("M", "level", SWEPT, True), "brightness": mean_of("M", "brightness", SWEPT, True),
         "heard": heard_at("M", SWEPT)}
    m["works"] = (m["level"][-1] - m["level"][0] >= _LEAST["level"]) or (m["brightness"][-1] - m["brightness"][0] >= _LEAST["brightness"])
    v = {"values": list(SWEPT_V), "depth": mean_of("V", "depth", SWEPT_V, False), "tremor": mean_of("V", "tremor", SWEPT_V, False)}
    v["by"] = ("pitch" if v["depth"][-1] - v["depth"][0] >= _LEAST["depth"]
               else "tremor" if v["tremor"][-1] - v["tremor"][0] >= _LEAST["tremor"] else None)
    v["works"] = v["by"] is not None
    measured = {"E": e, "M": m, "V": v}
    if not all(np.isfinite(value) for of in measured.values() for key in ("level", "brightness", "depth", "tremor") for value in of.get(key, ())):
        raise CannotMeasure("not_the_probe", "a measurement that is no number")
    return measured


def _rising(values) -> np.ndarray:
    """The nearest series that never falls (neighbours that fall are set to their mean)."""
    blocks = []  # [sum, count]
    for value in values:
        blocks.append([float(value), 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            total, count = blocks.pop()
            blocks[-1][0] += total
            blocks[-1][1] += count
    return np.concatenate([np.full(count, total / count) for total, count in blocks])


def _table(at: np.ndarray, does: np.ndarray, wanted: np.ndarray) -> list[int]:
    """For each of the 128 values the value to write: where the library does (`does`, at the
    values `at`, rising) what is wanted of that value."""
    does = _rising(does) + np.arange(len(does)) * 1e-9  # no two alike, so that every place can be found
    table = np.rint(np.interp(wanted, does, at)).astype(int)
    table[0] = 0
    return np.maximum.accumulate(np.clip(table, 0, 127)).tolist()


def tables_of(measured: dict) -> dict[str, list[int]]:
    """Per controller, for each value 0..127 that is meant, the value to write for this library."""
    plain = list(range(128))
    meant = np.arange(128)
    tables = {}

    e = measured["E"]
    if e["works"]:
        usual = 40 * np.log10(np.maximum(meant, 1) / 127)  # decibels below full: the square law of MIDI volume
        tables["E"] = _table(np.array(e["values"]), np.array(e["level"]), usual)
        tables["E"][127] = 127
    else:
        tables["E"] = plain

    m = measured["M"]
    if m["works"]:
        parts = []
        for what in ("level", "brightness"):
            # (of the loudness, what lies more than M_SPAN under the loudest is on the way to
            # silence, not a dynamic: it is not counted, and neither is how silent the silence is)
            does = _rising(np.maximum(m[what], -M_SPAN) if what == "level" else m[what])
            if does[-1] - does[0] >= _LEAST[what]:
                parts.append((does - does[0]) / (does[-1] - does[0]))
        place = np.mean(parts, axis=0)  # 0..1: how far through what the library does with M
        tables["M"] = _table(np.concatenate([[0], m["values"]]), np.concatenate([[0], place]), meant / 127)
        tables["M"][127] = 127
    else:
        tables["M"] = plain

    v = measured["V"]
    if v["works"]:
        does = _rising(v["depth" if v["by"] == "pitch" else "tremor"])
        tables["V"] = _table(np.array(v["values"]), (does - does[0]) / (does[-1] - does[0]), meant / 127)
    else:
        tables["V"] = plain
    return tables


@dataclass(frozen=True)
class Response:
    """A library as measured: per family of instrument, per controller, the table from the value
    meant to the value written."""

    tables: dict[str, dict[str, list[int]]]

    def through(self, attr: str, family: str, values: np.ndarray) -> np.ndarray:
        """A curve (0..1) as it is to be written for this library. A family that was not
        measured is answered with the mean of those that were."""
        if family in self.tables:
            table = np.array(self.tables[family][attr], dtype=float)
        else:
            table = np.mean([of_family[attr] for of_family in self.tables.values()], axis=0)
        return np.interp(np.asarray(values, dtype=float) * 127, np.arange(128), table) / 127
