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
