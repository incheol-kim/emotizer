import io

import mido
import pytest

from helpers import make_midi, messages
from string_emotizer.midi_io import parse_midi, write_midi
from string_emotizer.project import Lane, default_state


def piece(**first_track):
    """Two tracks; the first has a curve of CC11, pedal events, a pitch bend; the tempo changes."""
    return make_midi([
        {"name": "Violin", "notes": [(0, 1, 72, 80), (1, 2, 74, 80)],
         "cc": {11: [(0, 100), (1, 64)], 64: [(0.5, 127), (1.5, 0)]}, "bends": [(0.25, 1000)], **first_track},
        {"name": "Cello", "channel": 1, "notes": [(0, 4, 48, 80)], "cc": {11: [(0, 90), (2, 30)]}},
    ], tempos=[(0, 120), (2, 60)])


def opened(data):
    doc = parse_midi(data)
    return doc, default_state(doc)


def chunk(data, index):
    """The messages of one track chunk with their ticks: [(tick, message), ...]."""
    now, found = 0, []
    for message in mido.MidiFile(file=io.BytesIO(data)).tracks[index]:
        now += message.time
        found.append((now, message))
    return found


def without_cc(found, track, number):
    """The messages of a file (helpers.messages) without one controller of one track chunk."""
    return [m for m in found if not (m[0] == track and m[2][0] & 0xF0 == 0xB0 and m[2][1] == number)]


def test_nothing_rendered_gives_the_same_events():
    data = piece()
    _, state = opened(data)
    assert messages(write_midi(data, state)) == messages(data)


def test_a_rendered_lane_replaces_its_number_only():
    data = piece()
    doc, state = opened(data)
    state.lanes["1"]["E"] = Lane([(0, 40), (240, 80)], "render")
    written = write_midi(data, state)
    out = parse_midi(written)
    assert out.tracks[0].cc[11] == ((0, 40), (240, 80))
    assert out.tracks[0].cc[64] == doc.tracks[0].cc[64] and out.tracks[0].notes == doc.tracks[0].notes
    assert out.tracks[1] == doc.tracks[1]
    assert without_cc(messages(written), 1, 11) == without_cc(messages(data), 1, 11)  # the bend, the tempo, all else


def test_an_empty_rendered_lane_removes_the_number():
    data = piece()
    _, state = opened(data)
    state.lanes["1"]["E"] = Lane([], "render")
    out = parse_midi(write_midi(data, state))
    assert 11 not in out.tracks[0].cc and 64 in out.tracks[0].cc


def test_a_lane_of_the_file_is_not_written_even_when_it_was_changed():
    data = piece()
    _, state = opened(data)
    state.lanes["1"]["E"] = Lane([(0, 1)], "file")
    assert messages(write_midi(data, state)) == messages(data)


def test_a_track_that_is_off_is_written_as_it_came():
    data = piece()
    _, state = opened(data)
    state.lanes["1"]["E"] = Lane([(0, 40)], "render")  # rendered in the program, then switched off
    state.tracks["1"].on = False
    assert messages(write_midi(data, state)) == messages(data)


def test_a_removed_track_is_written_as_it_came():
    data = piece()
    _, state = opened(data)
    state.lanes["2"]["E"] = Lane([(0, 40)], "render")
    state.tracks["2"].removed = True
    assert messages(write_midi(data, state)) == messages(data)


def test_the_cc_numbers_of_the_state_are_used():
    data = piece(cc={21: [(0, 10), (1, 20)], 2: [(0, 99)]})
    doc, state = opened(data)
    state.cc["V"] = 2
    state.lanes["1"]["V"] = Lane([(0, 5), (480, 9)], "render")
    out = parse_midi(write_midi(data, state))
    assert out.tracks[0].cc[2] == ((0, 5), (480, 9))
    assert out.tracks[0].cc[21] == doc.tracks[0].cc[21]


def test_two_attributes_on_one_number_are_refused():
    data = piece()
    _, state = opened(data)
    state.cc["M"] = 11
    state.lanes["1"]["M"] = Lane([(0, 5)], "render")
    with pytest.raises(ValueError, match="11"):
        write_midi(data, state)


def test_both_channels_of_a_track_get_the_curve():
    data = make_midi([{"name": "Violins", "channel": 0, "notes": [(0, 2, 72, 80)], "cc": {11: [(0, 100), (1, 50)]},
                       "more": [(5, [(0, 2, 64, 80)])]}])
    _, state = opened(data)
    state.lanes["1"]["E"] = Lane([(0, 40), (240, 80)], "render")
    found = [(tick, m.channel, m.value) for tick, m in chunk(write_midi(data, state), 1)
             if m.type == "control_change" and m.control == 11]
    assert found == [(0, 0, 40), (0, 5, 40), (240, 0, 80), (240, 5, 80)]


def test_format_0_touches_only_its_channel():
    data = make_midi([
        {"channel": 0, "notes": [(0, 2, 72, 80)], "cc": {11: [(0, 100), (1, 50)]}},
        {"channel": 1, "notes": [(0, 2, 48, 80)], "cc": {11: [(0, 90), (1, 30)]}},
    ], format=0)
    doc, state = opened(data)
    state.lanes["0:0"]["E"] = Lane([(0, 7)], "render")
    out = parse_midi(write_midi(data, state))
    assert out.tracks[0].cc[11] == ((0, 7),)
    assert out.tracks[1] == doc.tracks[1]


def test_cc_at_a_notes_tick_comes_before_the_note_and_after_what_ended():
    data = make_midi([{"notes": [(0, 1, 72, 80), (1, 1, 74, 80)]}])
    _, state = opened(data)
    state.lanes["1"]["E"] = Lane([(0, 40), (480, 80)], "render")
    kinds = [(tick, m.type) for tick, m in chunk(write_midi(data, state), 1) if not m.is_meta]
    assert kinds == [(0, "control_change"), (0, "note_on"),
                     (480, "note_off"), (480, "control_change"), (480, "note_on"), (960, "note_off")]


def test_end_of_track_stays_last():
    data = make_midi([{"notes": [(0, 1, 72, 80)]}])
    _, state = opened(data)
    state.lanes["1"]["E"] = Lane([(0, 40), (5000, 80)], "render")  # beyond the track's end
    found = chunk(write_midi(data, state), 1)
    assert found[-1][1].type == "end_of_track" and found[-1][0] == 5000
    assert [m.type for _, m in found].count("end_of_track") == 1


def test_events_in_any_order_are_written_in_order():
    data = make_midi([{"notes": [(0, 2, 72, 80)]}])
    _, state = opened(data)
    state.lanes["1"]["E"] = Lane([(480, 80), (0, 40)], "render")
    assert parse_midi(write_midi(data, state)).tracks[0].cc[11] == ((0, 40), (480, 80))


# --- what the review of stage 1 found -------------------------------------------------------------

def with_escape():
    """A file whose second track holds an escape event (F7 ...), which a MIDI library writes back
    as another kind of event when it writes the track anew."""
    file = mido.MidiFile(file=io.BytesIO(piece()))
    raw = io.BytesIO()
    file.save(file=raw)
    data = bytearray(raw.getvalue())
    marker = bytes([0x00, 0xFF, 0x03, 0x05]) + b"Cello"  # the second track's name event
    at = data.index(marker)
    escape = bytes([0x00, 0xF7, 0x03, 0x01, 0x02, 0x03])
    length_at = data.rindex(b"MTrk", 0, at) + 4
    length = int.from_bytes(data[length_at:length_at + 4], "big") + len(escape)
    data[length_at:length_at + 4] = length.to_bytes(4, "big")
    data[at + len(marker):at + len(marker)] = escape
    return bytes(data)


def test_nothing_rendered_gives_the_very_bytes():
    data = piece()
    assert write_midi(data, default_state(parse_midi(data))) == data


def test_a_track_that_is_not_touched_keeps_its_very_bytes():
    data = with_escape()
    doc, state = opened(data)
    state.lanes["1"]["E"] = Lane([(0, 40), (240, 80)], "render")
    written = write_midi(data, state)
    assert parse_midi(written).tracks[0].cc[11] == ((0, 40), (240, 80))
    start = data.index(b"MTrk", data.index(b"Cello") - 30)  # the second track's chunk, to the end of the file
    assert written.endswith(data[start:])


def test_notes_that_are_no_music_are_saved_as_they_came():
    import dataclasses
    from string_emotizer.project import apply_render
    from string_emotizer.render import render

    tune = [(8 + i, 1, 50 + i % 5, 80) for i in range(8)]
    data = make_midi([{"name": "Cello", "notes": [(0, 0.5, 36, 80), (0, 0.1, 12, 80), *tune, (10, 0.1, 14, 80)]}])
    doc = parse_midi(data)
    assert len(doc.tracks[0].aside) == 3
    state = default_state(doc)
    written = write_midi(data, dataclasses.replace(state, lanes=apply_render(state, render(doc, state))))
    again = parse_midi(written)
    assert again.tracks[0].notes == doc.tracks[0].notes  # every note, the switches and the place-holder too
    assert again.tracks[0].cc[11][0][0] >= 480 * 7  # and the curves begin with the music


# --- another tempo than the file's ------------------------------------------------------------------

def tempos_of(data):
    """The tempo events of a file: [(track chunk, tick, microseconds a quarter), ...]."""
    found = []
    for index, track in enumerate(mido.MidiFile(file=io.BytesIO(data)).tracks):
        now = 0
        for message in track:
            now += message.time
            if message.type == "set_tempo":
                found.append((index, now, message.tempo))
    return found


def test_the_files_own_tempo_writes_the_very_bytes():
    data = piece()
    doc, state = opened(data)
    assert write_midi(data, state) == data
    state.bpm = 120  # (the file begins at 120)
    assert write_midi(data, state) == data


def test_another_tempo_is_written_and_every_change_of_tempo_with_it_in_proportion():
    data = piece()  # 120, then 60 from beat 2
    doc, state = opened(data)
    state.bpm = 60
    written = write_midi(data, state)
    assert tempos_of(data) == [(0, 0, 500_000), (0, 960, 1_000_000)]
    assert tempos_of(written) == [(0, 0, 1_000_000), (0, 960, 2_000_000)]
    again = parse_midi(written)
    assert again.tempo == doc.tempo.at_bpm(60)
    # nothing else has moved: the notes and the controllers at their ticks, the other chunks to the byte
    assert [track.notes for track in again.tracks] == [track.notes for track in doc.tracks]
    assert [track.cc for track in again.tracks] == [track.cc for track in doc.tracks]
    assert again.length == doc.length and again.time_sigs == doc.time_sigs
    for index in (1, 2):
        assert raw_chunks(written)[index] == raw_chunks(data)[index]


def raw_chunks(data):
    """The track chunks of a file, each as its bytes."""
    at, found = 14, []
    while at + 8 <= len(data):
        size = 8 + int.from_bytes(data[at + 4:at + 8], "big")
        found.append(data[at:at + size])
        at += size
    return found


def test_a_tempo_and_rendered_curves_are_written_together():
    data = piece()
    doc, state = opened(data)
    state.bpm = 90
    state.lanes["1"]["E"] = Lane([(0, 10), (480, 20)], "render")
    written = write_midi(data, state)
    again = parse_midi(written)
    assert again.tempo == doc.tempo.at_bpm(90)
    assert again.tracks[0].cc[11] == ((0, 10), (480, 20))
    assert raw_chunks(written)[2] == raw_chunks(data)[2]  # (the cello: neither rendered nor a place of the tempo)


def test_a_file_that_names_no_tempo_is_given_one_at_its_start():
    data = make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80)]}], tempos=[])
    doc, state = opened(data)
    assert tempos_of(data) == [] and doc.tempo.bpm == 120
    state.bpm = 72
    written = write_midi(data, state)
    assert tempos_of(written) == [(0, 0, 833_333)]
    assert [track.notes for track in parse_midi(written).tracks] == [track.notes for track in doc.tracks]
    assert chunk(written, 0)[-1][1].type == "end_of_track"


def test_a_file_that_begins_without_a_tempo_and_names_one_later_gets_both():
    data = make_midi([{"name": "Violin", "notes": [(0, 8, 72, 80)]}], tempos=[(4, 60)])
    doc, state = opened(data)
    state.bpm = 60  # (it began at 120: everything half as fast)
    assert tempos_of(write_midi(data, state)) == [(0, 0, 1_000_000), (0, 1920, 2_000_000)]


def test_in_a_file_of_one_chunk_the_tempo_is_written_into_that_chunk():
    data = make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80)], "cc": {11: [(0, 100)]}}], format=0, tempos=[(0, 100)])
    doc, state = opened(data)
    state.bpm = 50
    state.lanes[doc.tracks[0].id]["E"] = Lane([(0, 30)], "render")
    again = parse_midi(write_midi(data, state))
    assert again.tempo.changes == ((0, 1_200_000),)
    assert again.tracks[0].cc[11] == ((0, 30),) and again.tracks[0].notes == doc.tracks[0].notes
