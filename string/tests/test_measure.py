"""Measuring how a sample library answers the three controllers, from a recording of the probe."""

import io

import mido
import numpy as np
import pytest

from helpers import recording_of, write_wav
from string_emotizer import measure
from string_emotizer.measure import CannotMeasure, plan, probe_midi, read_wav, tables_of
from string_emotizer.render.features import FAMILIES, LOWEST

CC = {"E": 11, "M": 1, "V": 21}
RATE = 22050


# A made-up library. M: 20 dB between the softest and the loudest layer, most of it in the upper
# half of the controller, and brighter as it goes; E: a fader of 36 dB that is even in decibels
# (not the square law); V: up to 30 cents, slowly at first.
def m_level(m):
    return -20 * (1 - (m / 127) ** 2)


def lib_level(e, m):
    return -36 * (1 - e / 127) + m_level(m)


def lib_brightness(m):
    return (m / 127) ** 2


def lib_vibrato(v):
    return 30 * (v / 127) ** 2


@pytest.fixture(scope="module")
def measured():
    steps = plan("violin")
    samples = recording_of(steps, RATE, level=lib_level, brightness=lib_brightness, vibrato=lib_vibrato, starts_at=1.7)
    return measure.measure(samples, RATE, "violin")


def test_the_probe_plays_every_value_on_notes_the_instrument_has():
    for family in FAMILIES:
        steps = plan(family)
        assert all(step.pitch >= LOWEST[family] for step in steps)
        for attr, values in (("E", measure.SWEPT), ("M", measure.SWEPT), ("V", measure.SWEPT_V)):
            of_attr = [step for step in steps if step.attr == attr]
            assert sorted({step.value for step in of_attr}) == sorted(values)
            assert len(of_attr) == 3 * len(values)  # on three notes: low, middle and high
        assert all(a.end < b.start for a, b in zip(steps, steps[1:]))
        assert steps[-1].end < 300  # five minutes at most


def test_the_probe_file_sets_each_controller_before_the_note_it_is_for():
    numbers = {"E": 7, "M": 2, "V": 3}
    file = mido.MidiFile(file=io.BytesIO(probe_midi("cello", numbers)))
    seconds, now, held, notes = 0.0, {}, {}, []
    tempo = 500000
    for message in mido.merge_tracks(file.tracks):
        seconds += mido.tick2second(message.time, file.ticks_per_beat, tempo)
        if message.type == "set_tempo":
            tempo = message.tempo
        elif message.type == "control_change":
            held[message.control] = message.value
        elif message.type == "note_on" and message.velocity:
            notes.append((round(seconds, 3), message.note, dict(held)))
    steps = plan("cello")
    assert len(notes) == len(steps)
    for (start, pitch, cc), step in zip(notes, steps):
        assert start == pytest.approx(step.start, abs=0.002) and pitch == step.pitch
        if step.attr in numbers:
            assert cc[numbers[step.attr]] == step.value
            others = {a: measure.HELD[a] for a in numbers if a != step.attr}
            assert all(cc[numbers[a]] == value for a, value in others.items())


@pytest.mark.parametrize("how", [dict(bits=16), dict(bits=24, channels=2), dict(bits=8), dict(bits=32), dict(floating=True, channels=2)])
def test_a_wav_file_is_read_whatever_its_numbers_are(tmp_path, how):
    wave = 0.5 * np.sin(2 * np.pi * 440 * np.arange(4410) / 44100)
    write_wav(tmp_path / "a.wav", wave, 44100, **how)
    rate, samples = read_wav(tmp_path / "a.wav")
    assert rate == 44100 and len(samples) == 4410
    assert np.abs(samples - wave).max() < (0.02 if how.get("bits") == 8 else 1e-3)


def test_a_file_that_is_no_wav_is_refused(tmp_path):
    (tmp_path / "a.wav").write_bytes(b"ID3 this is something else")
    with pytest.raises(CannotMeasure) as refused:
        read_wav(tmp_path / "a.wav")
    assert refused.value.kind == "not_wav"


def test_the_levels_the_library_plays_are_found(measured):
    m, e = measured["M"], measured["E"]
    assert m["values"] == list(measure.SWEPT)
    assert np.allclose(m["level"], [m_level(v) for v in measure.SWEPT], atol=1.0)  # decibels below the top
    assert np.allclose(e["level"], [-36 * (1 - v / 127) for v in measure.SWEPT], atol=1.0)
    assert m["brightness"][-1] - m["brightness"][0] > 0.5  # octaves: the top layer is brighter


def test_the_depth_of_the_vibrato_is_found(measured):
    v = measured["V"]
    assert v["values"] == list(measure.SWEPT_V)
    assert np.allclose(v["depth"], [lib_vibrato(x) for x in measure.SWEPT_V], atol=3.0)  # cents


def test_where_the_recording_begins_does_not_matter():
    steps = plan("cello")
    for starts_at in (0.0, 4.3, -0.4):
        samples = recording_of(steps, RATE, level=lib_level, brightness=lib_brightness, vibrato=lib_vibrato, starts_at=starts_at)
        found = measure.measure(samples, RATE, "cello")
        assert np.allclose(found["M"]["level"], [m_level(v) for v in measure.SWEPT], atol=1.0), starts_at


def test_the_tables_make_the_library_answer_evenly(measured):
    tables = tables_of(measured)
    assert all(len(tables[a]) == 128 for a in CC)
    for a in CC:
        assert all(b >= a_ for a_, b in zip(tables[a], tables[a][1:]))  # more is never less
    # E: what is written for a value sounds as loud as the usual law makes that value (the square law)
    for value in (40, 64, 90, 110, 127):
        wanted = 40 * np.log10(value / 127)
        assert -36 * (1 - tables["E"][value] / 127) == pytest.approx(wanted, abs=1.5)
    # M: this library does little with the lower half of the controller, so a curve is written higher up
    assert tables["M"][32] > 60 and tables["M"][64] > 85
    # V: half the value is half the depth
    for value in (32, 64, 96):
        assert lib_vibrato(tables["V"][value]) / 30 == pytest.approx(value / 127, abs=0.1)
    assert tables["E"][0] == tables["M"][0] == tables["V"][0] == 0 and tables["M"][127] == 127


def test_m_is_written_so_that_half_way_up_is_half_way_through_what_the_library_does():
    # a library whose layers differ in loudness only, by 20 dB, most of it in the upper half
    values = list(measure.SWEPT)
    louder_only = {"E": {"values": values, "level": [0.0] * 9, "works": False},
                   "M": {"values": values, "level": [m_level(v) for v in values], "brightness": [0.0] * 9, "works": True},
                   "V": {"values": list(measure.SWEPT_V), "depth": [0.0] * 5, "tremor": [0.0] * 5, "by": None, "works": False}}
    table = tables_of(louder_only)["M"]
    for value in (32, 64, 96):
        assert (table[value] / 127) ** 2 == pytest.approx(value / 127, abs=0.03)
    assert table[0] == 0 and table[127] == 127
    # one whose layers differ in brightness as well, evenly: the two are taken together
    both = {**louder_only, "M": {**louder_only["M"], "brightness": [v / 127 - 1 for v in values]}}
    mixed = tables_of(both)["M"]
    for value in (32, 64, 96):
        assert 0.5 * (mixed[value] / 127) ** 2 + 0.5 * mixed[value] / 127 == pytest.approx(value / 127, abs=0.03)


def test_a_controller_the_library_does_not_hear_is_left_as_it_is():
    steps = plan("violin")
    samples = recording_of(steps, RATE, level=lib_level, brightness=lib_brightness, vibrato=lambda v: 0.0)
    found = measure.measure(samples, RATE, "violin")
    assert found["V"]["works"] is False and found["M"]["works"] is True and found["E"]["works"] is True
    assert tables_of(found)["V"] == list(range(128))


def test_a_recording_of_something_else_is_refused():
    rng = np.random.default_rng(1)
    with pytest.raises(CannotMeasure) as refused:
        measure.measure(rng.normal(0, 0.1, RATE * 240), RATE, "violin")
    assert refused.value.kind == "not_the_probe"
    with pytest.raises(CannotMeasure) as refused:
        measure.measure(np.zeros(RATE * 240), RATE, "violin")
    assert refused.value.kind == "silent"
    with pytest.raises(CannotMeasure) as refused:
        measure.measure(rng.normal(0, 0.1, RATE * 20), RATE, "violin")
    assert refused.value.kind == "too_short"


def test_a_response_passes_values_through_the_table_of_the_tracks_family():
    from string_emotizer.measure import Response

    half = [min(127, 2 * value) for value in range(128)]
    response = Response({"violin": {"E": list(range(128)), "M": half, "V": list(range(128))}})
    values = np.array([0.0, 0.25, 0.5, 1.0])
    assert np.allclose(response.through("M", "violin", values), [0.0, 0.5, 1.0, 1.0], atol=0.01)
    assert np.allclose(response.through("E", "violin", values), values)
    assert np.allclose(response.through("M", "cello", values), [0.0, 0.5, 1.0, 1.0], atol=0.01)  # not measured: as the others are


# --- what a fresh reviewer found ----------------------------------------------------------------------

def test_samples_that_are_no_numbers_do_not_spoil_a_measurement(tmp_path):
    steps = plan("violin")
    samples = recording_of(steps, RATE, level=lib_level, brightness=lib_brightness, vibrato=lib_vibrato, starts_at=1.7)
    spoiled = samples.copy()
    spoiled[100] = np.nan  # in the silence before the probe
    spoiled[int(31.0 * RATE)] = np.inf  # inside a note
    spoiled[int(64.0 * RATE)] = -np.inf
    found = measure.measure(spoiled, RATE, "violin")
    assert np.allclose(found["M"]["level"], [m_level(v) for v in measure.SWEPT], atol=1.0)
    assert all(np.isfinite(value) for a in CC for key in found[a] if isinstance(found[a][key], list) for value in found[a][key])
    write_wav(tmp_path / "a.wav", [0.1, 0.2, 0.3], 44100, floating=True)
    raw = bytearray((tmp_path / "a.wav").read_bytes())
    raw[-4:] = np.array([np.nan], dtype="<f4").tobytes()
    (tmp_path / "a.wav").write_bytes(raw)
    assert np.isfinite(read_wav(tmp_path / "a.wav")[1]).all()


def test_a_library_that_falls_silent_at_the_bottom_of_m_is_measured_the_same_whatever_the_noise():
    # M as loudness itself, down to nothing at 1: what is half-way through it must not hang on how
    # quiet the recording's silence is
    def level(e, m):
        return -30 * (1 - e / 127) + (20 * np.log10(m / 127) if m > 1 else -150)

    tables = []
    for noise in (0.0, 1e-3):
        samples = recording_of(plan("violin"), RATE, level=level, brightness=lambda m: 0.5, vibrato=lib_vibrato, noise=noise)
        found = measure.measure(samples, RATE, "violin")
        assert found["M"]["heard"][0] is False and all(found["M"]["heard"][1:])
        tables.append(tables_of(found)["M"])
    quiet, noisy = tables
    for value, written in ((32, 10), (64, 23), (96, 55)):  # even steps of loudness over the 30 dB that count as dynamics
        assert quiet[value] == pytest.approx(written, abs=5) and abs(quiet[value] - noisy[value]) <= 3


def test_a_recording_of_another_instruments_probe_is_refused():
    samples = recording_of(plan("viola"), RATE, level=lib_level, brightness=lib_brightness, vibrato=lib_vibrato)
    with pytest.raises(CannotMeasure) as refused:
        measure.measure(samples, RATE, "violin")  # the same notes in time, an octave apart
    assert refused.value.kind == "other_notes"


def test_the_controllers_of_a_long_note_are_set_half_a_second_before_it():
    file = mido.MidiFile(file=io.BytesIO(probe_midi("violin", CC)))
    seconds, last_set, gaps = 0.0, None, []
    for message in mido.merge_tracks(file.tracks):
        seconds += mido.tick2second(message.time, file.ticks_per_beat, 500000)
        if message.type == "control_change":
            last_set = seconds
        elif message.type == "note_on" and message.velocity:
            gaps.append(round(seconds - last_set, 2))
    assert gaps[:measure.MARKS] == [0.15] * measure.MARKS and set(gaps[measure.MARKS:]) == {measure.SET_BEFORE}
