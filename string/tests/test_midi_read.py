import pytest

from helpers import make_midi
from string_emotizer.midi_io import Note, UnsupportedMidi, parse_midi


def test_notes_names_and_numbers():
    doc = parse_midi(make_midi([
        {"name": "Violin I", "notes": [(0, 1, 67, 80), (1, 2, 69, 70)]},
        {"name": "Cello", "channel": 1, "program": 42, "notes": [(0, 4, 48, 64)]},
    ]))
    assert doc.ppq == 480
    assert [(t.id, t.number, t.name) for t in doc.tracks] == [("1", 1, "Violin I"), ("2", 2, "Cello")]
    assert doc.tracks[0].notes == (Note(0, 480, 67, 80, 0), Note(480, 960, 69, 70, 0))
    assert doc.tracks[0].program is None and doc.tracks[0].channels == (0,)
    assert doc.tracks[1].program == 42 and doc.tracks[1].channels == (1,)
    assert doc.length == 1920


def test_a_track_without_notes_gets_no_number():
    doc = parse_midi(make_midi([
        {"name": "Violin", "notes": [(0, 1, 67, 80)]},
        {"name": "Markers"},
        {"name": "Viola", "notes": [(0, 1, 60, 80)]},
    ]))
    assert [(t.id, t.number, t.name) for t in doc.tracks] == [("1", 1, "Violin"), ("3", 2, "Viola")]


def test_format_0_gives_a_track_for_each_channel():
    doc = parse_midi(make_midi([
        {"name": "Strings", "channel": 0, "program": 40, "notes": [(0, 1, 67, 80)], "cc": {11: [(0, 90)]}},
        {"channel": 1, "program": 42, "notes": [(1, 1, 48, 80)], "cc": {11: [(1, 50)]}},
    ], format=0))
    assert [(t.id, t.number, t.name, t.channels, t.program) for t in doc.tracks] == [
        ("0:0", 1, "Strings (ch 1)", (0,), 40), ("0:1", 2, "Strings (ch 2)", (1,), 42)]
    assert doc.tracks[0].cc[11] == ((0, 90),) and doc.tracks[1].cc[11] == ((480, 50),)
    assert [n.pitch for n in doc.tracks[1].notes] == [48]


def test_format_0_without_a_name():
    doc = parse_midi(make_midi([{"channel": 3, "notes": [(0, 1, 67, 80)]}], format=0))
    assert doc.tracks[0].name == "ch 4"


def test_cc_events_are_kept_by_number():
    doc = parse_midi(make_midi([{"notes": [(0, 2, 67, 80)], "cc": {11: [(0, 100), (1, 64)], 64: [(0.5, 127)]}}]))
    assert doc.tracks[0].cc[11] == ((0, 100), (480, 64))
    assert doc.tracks[0].cc[64] == ((240, 127),)
    assert 1 not in doc.tracks[0].cc


def test_tempo_and_time_signatures_from_any_track():
    data = make_midi([{"notes": [(0, 8, 67, 80)]}], tempos=[(0, 120), (2, 60)], time_sigs=[(0, 3, 4), (3, 6, 8)])
    doc = parse_midi(data)
    assert doc.tempo.changes == ((0, 500_000), (960, 1_000_000))
    assert doc.time_sigs == ((0, 3, 4), (1440, 6, 8))
    assert doc.tempo.seconds(1440) == pytest.approx(2.0)


def test_without_tempo_or_time_signature_it_is_120_and_four_four():
    doc = parse_midi(make_midi([{"notes": [(0, 1, 67, 80)]}], tempos=[], time_sigs=[]))
    assert doc.tempo.changes == ((0, 500_000),)
    assert doc.time_sigs == ((0, 4, 4),)


def test_a_note_left_on_ends_with_the_track():
    doc = parse_midi(make_midi([{"notes": [(0, None, 67, 80), (2, 1, 72, 80)]}]))
    assert doc.tracks[0].notes == (Note(0, 1440, 67, 80, 0), Note(960, 480, 72, 80, 0))


def test_the_same_pitch_twice_ends_the_first_first():
    doc = parse_midi(make_midi([{"notes": [(0, 2, 67, 80), (1, 2, 67, 70)]}]))
    assert doc.tracks[0].notes == (Note(0, 960, 67, 80, 0), Note(480, 960, 67, 70, 0))


def test_a_track_of_two_channels_is_one_track():
    doc = parse_midi(make_midi([{"name": "Violins", "channel": 0, "notes": [(0, 1, 67, 80)],
                                 "more": [(5, [(1, 1, 64, 80)])]}]))
    assert len(doc.tracks) == 1
    assert doc.tracks[0].channels == (0, 5)
    assert [(n.pitch, n.channel) for n in doc.tracks[0].notes] == [(67, 0), (64, 5)]


@pytest.mark.parametrize("encoding", ["utf-8", "cp949"])
def test_korean_track_name(encoding):
    doc = parse_midi(make_midi([{"name": "바이올린 1", "name_encoding": encoding, "notes": [(0, 1, 67, 80)]}]))
    assert doc.tracks[0].name == "바이올린 1"


def test_smpte_time_is_refused():
    data = bytearray(make_midi([{"notes": [(0, 1, 67, 80)]}]))
    data[12:14] = bytes([0xE7, 0x28])  # the header's division: 25 frames a second, 40 ticks a frame
    with pytest.raises(UnsupportedMidi, match="SMPTE"):
        parse_midi(bytes(data))


def test_format_2_is_refused():
    with pytest.raises(UnsupportedMidi, match="format 2"):
        parse_midi(make_midi([{"notes": [(0, 1, 67, 80)]}], format=2))


def test_rubbish_is_refused():
    with pytest.raises(UnsupportedMidi):
        parse_midi(b"hello")
    with pytest.raises(UnsupportedMidi):
        parse_midi(b"")


def test_notes_that_are_no_music_are_marked_and_the_page_is_told():
    from string_emotizer.midi_io import doc_to_json

    tune = [(4 + i, 1, 67 + i % 5, 80) for i in range(12)]
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 0.1, 24, 80), *tune, (8, 0.1, 26, 80)]},
                                {"name": "Viola", "notes": [(i, 1, 60, 80) for i in range(8)]}]))
    violin, viola = doc.tracks
    assert sorted(violin.notes[place].pitch for place in violin.aside) == [24, 26] and len(violin.notes) == 14  # the notes are all there
    assert viola.aside == frozenset()
    said = doc_to_json(doc)["tracks"]
    assert said[0]["aside"] == sorted(violin.aside) and said[1]["aside"] == []
