"""What the tests make up to work on: small MIDI files, and ways to look into one."""

import io

import mido


def make_midi(tracks, *, ppq=480, tempos=((0, 120),), time_sigs=((0, 4, 4),), format=1, extra_meta=()):
    """A MIDI file as bytes.

    tracks: a list of dicts, each a track with notes:
      name      the track's name (left out: no name event); name_encoding says how it is written
      channel   0..15 (default: the track's place in the list)
      program   a program change at the start (left out: none)
      notes     [(start beat, length in beats, pitch, velocity), ...]; a length of None leaves the note on
      cc        {controller number: [(beat, value), ...]}
      bends     [(beat, pitch wheel value), ...]
      more      [(channel, [(start beat, length, pitch, velocity), ...])]: notes on other channels of the same track
    tempos: [(beat, bpm)], time_sigs: [(beat, numerator, denominator)], both in a conductor track
    (format 1) or in the one track (format 0). extra_meta: [(beat, mido.MetaMessage)] for the same place.
    """
    def ticks(beat):
        return round(beat * ppq)

    conductor = []
    for beat, bpm in tempos:
        conductor.append((ticks(beat), 0, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm))))
    for beat, numerator, denominator in time_sigs:
        conductor.append((ticks(beat), 0, mido.MetaMessage("time_signature", numerator=numerator, denominator=denominator)))
    for beat, message in extra_meta:
        conductor.append((ticks(beat), 0, message))

    made = []
    for place, spec in enumerate(tracks):
        channel = spec.get("channel", place)
        events = []
        if "name" in spec:
            text = spec["name"].encode(spec.get("name_encoding", "utf-8")).decode("latin-1")
            events.append((0, 0, mido.MetaMessage("track_name", name=text)))
        if spec.get("program") is not None:
            events.append((0, 1, mido.Message("program_change", channel=channel, program=spec["program"])))
        for number, points in spec.get("cc", {}).items():
            for beat, value in points:
                events.append((ticks(beat), 2, mido.Message("control_change", channel=channel, control=number, value=value)))
        for beat, value in spec.get("bends", ()):
            events.append((ticks(beat), 2, mido.Message("pitchwheel", channel=channel, pitch=value)))
        for ch, notes in [(channel, spec.get("notes", ())), *spec.get("more", ())]:
            for start, length, pitch, velocity in notes:
                events.append((ticks(start), 3, mido.Message("note_on", channel=ch, note=pitch, velocity=velocity)))
                if length is not None:
                    events.append((ticks(start + length), 1, mido.Message("note_off", channel=ch, note=pitch, velocity=0)))
        made.append(events)

    file = mido.MidiFile(type=format, ticks_per_beat=ppq)
    if format == 0:
        groups = [conductor + [event for events in made for event in events]]
    else:
        groups = [conductor] + made
    for events in groups:
        track = mido.MidiTrack()
        now = 0
        for tick, _, message in sorted(events, key=lambda e: (e[0], e[1])):
            track.append(message.copy(time=tick - now))
            now = tick
        track.append(mido.MetaMessage("end_of_track", time=0))
        file.tracks.append(track)
    out = io.BytesIO()
    file.save(file=out)
    return out.getvalue()


def messages(data):
    """Every message of a MIDI file as (track, tick, bytes): two files that give the same list say the same."""
    file = mido.MidiFile(file=io.BytesIO(data))
    found = []
    for place, track in enumerate(file.tracks):
        now = 0
        for message in track:
            now += message.time
            found.append((place, now, tuple(message.bytes())))
    return found


def write_wav(path, samples, rate, *, bits=16, channels=1, floating=False):
    """A WAV file of mono samples (-1..1), as 8, 16, 24 or 32 bit integers or 32 bit floats, the
    same signal in every channel."""
    import struct

    import numpy as np

    samples = np.clip(np.asarray(samples, dtype=float), -1, 1)
    if floating:
        body = np.repeat(samples.astype("<f4"), channels).tobytes()
        kind, bits = 3, 32
    elif bits == 8:
        body = np.repeat((samples * 127 + 128).astype(np.uint8), channels).tobytes()
        kind = 1
    elif bits == 24:
        whole = np.repeat((samples * (2 ** 23 - 1)).astype("<i4"), channels)
        body = whole.view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
        kind = 1
    else:
        body = np.repeat((samples * (2 ** (bits - 1) - 1)).astype(f"<i{bits // 8}"), channels).tobytes()
        kind = 1
    width = bits // 8
    fmt = struct.pack("<HHIIHH", kind, channels, rate, rate * channels * width, channels * width, bits)
    with open(path, "wb") as file:
        file.write(b"RIFF" + struct.pack("<I", 4 + 8 + len(fmt) + 8 + len(body)) + b"WAVE")
        file.write(b"fmt " + struct.pack("<I", len(fmt)) + fmt)
        file.write(b"data" + struct.pack("<I", len(body)) + body)


def recording_of(steps, rate, *, level, brightness, vibrato, starts_at=0.0, tail=0.25, noise=1e-4, seed=0):
    """What a made-up sample library plays for the steps of a probe (measure.plan), as samples.

    level(e, m): decibels below full; brightness(m): how fast the overtones fall off (0: dull,
    1: bright); vibrato(v): cents either way. `starts_at`: seconds of silence before the probe's
    beginning (negative: the recording begins after it). A note fades in over 80 ms and dies
    away over `tail` seconds.
    """
    import numpy as np

    held = {"E": 127, "M": 96, "V": 0}
    length = int((steps[-1].end + tail + 1.0) * rate)
    out = np.zeros(length)
    for step in steps:
        cc = dict(held)
        if step.attr in cc:
            cc[step.attr] = step.value
        n = int((step.end - step.start + tail) * rate)
        t = np.arange(n) / rate
        f0 = 440 * 2 ** ((step.pitch - 69) / 12)
        phase = 2 * np.pi * f0 * t + (vibrato(cc["V"]) / 1200 * np.log(2) * f0 / 5.5) * -np.cos(2 * np.pi * 5.5 * t)
        falloff = 2.4 - 1.6 * brightness(cc["M"])
        tone = sum(np.sin(k * phase) / k ** falloff for k in range(1, 13) if k * f0 < rate / 2.2)
        tone /= np.sqrt(2 * (tone ** 2).mean())  # as loud as a sine of full height, whatever its overtones
        envelope = np.minimum(1, t / 0.08) * np.where(t < step.end - step.start, 1.0, np.exp(-(t - (step.end - step.start)) / (tail / 5)))
        first = int(step.start * rate)
        out[first:first + n] += 0.2 * 10 ** (level(cc["E"], cc["M"]) / 20) * tone * envelope
    out += np.random.default_rng(seed).normal(0, noise, length)
    shift = int(round(starts_at * rate))
    return np.concatenate([np.zeros(shift), out]) if shift >= 0 else out[-shift:]
