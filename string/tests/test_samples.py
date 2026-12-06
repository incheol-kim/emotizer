"""The public test pieces of samples/ (SOURCES.md) through the program: real files, as they come."""

from pathlib import Path

import pytest

from string_emotizer.instruments import assign_instruments
from string_emotizer.midi_io import parse_midi

SAMPLES = Path(__file__).parent.parent / "samples"
ALL = sorted(path.name for path in SAMPLES.glob("*.mid"))


def read(name):
    return parse_midi((SAMPLES / name).read_bytes())


def test_the_twelve_pieces_are_there():
    assert len(ALL) == 12


@pytest.mark.parametrize("name, expected", [
    # five-part strings, named in Italian by LilyPond
    ("grieg-aases-death.mid", [("vn1", True), ("vn2", True), ("va", True), ("vc", True), ("cb", True)]),
    # no names at all: the programs and the ranges
    ("mozart-k525-1.mid", [("vn1", False), ("vn2", False), ("va", False), ("vc", False)]),
    # MuseScore's names
    ("haydn-op76-3-emperor.mid", [("vn1", True), ("vn2", True), ("va", True), ("vc", True)]),
    # two solo violins and strings: some names empty, the strings' program a harpsichord's
    ("bach-bwv1043-double-concerto.mid",
     [("vn1", False), ("vn2", True), ("vn1", False), ("vn2", True), ("va", True), ("vc", False)]),
])
def test_samples_get_the_expected_instruments(name, expected):
    doc = read(name)
    found = assign_instruments(doc.tracks)
    assert [found[track.id] for track in doc.tracks] == expected


def test_the_strings_of_an_orchestra_are_found_by_name():
    doc = read("beethoven-coriolan.mid")
    found = assign_instruments(doc.tracks)
    by_name = {track.name: found[track.id] for track in doc.tracks}
    assert by_name["violino1:violinoi"] == ("vn1", True)
    assert by_name["violino2:violinoii"] == ("vn2", True)
    assert by_name["viole:shared"] == ("va", True)
    assert by_name["violoncelloStaff:"] == ("vc", True)
    assert by_name["contrabassoStaff:"] == ("cb", True)
    assert by_name["fagotti:"][1] is False and by_name["timpani:"][1] is False


def test_a_choirs_bass_is_not_the_contrabass():
    doc = read("handel-hallelujah.mid")
    found = assign_instruments(doc.tracks)
    by_name = {track.name: found[track.id] for track in doc.tracks}
    assert by_name[":Bass"][1] is False
    assert by_name["ViolinI:"] == ("vn1", True) and by_name["Cello:"] == ("vc", True)


@pytest.mark.parametrize("name", ALL)
def test_samples_come_back_the_same(name):
    from helpers import messages
    from string_emotizer.midi_io import write_midi
    from string_emotizer.project import default_state

    data = (SAMPLES / name).read_bytes()
    assert messages(write_midi(data, default_state(parse_midi(data)))) == messages(data)


def test_five_part_strings_get_every_lane():
    from string_emotizer.project import default_state
    from string_emotizer.render import render

    doc = read("grieg-aases-death.mid")
    made = render(doc, default_state(doc))
    assert [set(made[track.id]) for track in doc.tracks] == [{"E", "M", "V"}] * 5
    assert all(len(events) > 20 for lanes in made.values() for events in lanes.values())


def test_a_long_sample_renders_in_time():
    import time

    from string_emotizer.project import default_state
    from string_emotizer.render import render

    doc = read("borodin-quartet-2.mid")  # 29 minutes, four tracks of 3,300 to 4,600 notes
    began = time.perf_counter()
    made = render(doc, default_state(doc))
    assert time.perf_counter() - began < 10
    assert len(made) == 4


@pytest.mark.parametrize("name", ALL)
def test_samples_come_back_byte_for_byte(name):
    from string_emotizer.midi_io import write_midi
    from string_emotizer.project import default_state

    data = (SAMPLES / name).read_bytes()
    assert write_midi(data, default_state(parse_midi(data))) == data
