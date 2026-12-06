"""Which notes of a track are music at all, whatever the instrument: key switches and notes put in to hold a place are not."""

from string_emotizer.midi_io import Note
from string_emotizer.notes import aside

PPQ = 480


def notes(*spec):
    """(beat, beats, pitch) each."""
    return [Note(round(beat * PPQ), round(length * PPQ), pitch, 80, 0) for beat, length, pitch in spec]


def tune(low=67, start=0, count=16):
    return [(start + i, 1, low + [0, 2, 4, 5, 7, 9, 7, 5][i % 8]) for i in range(count)]


def test_a_plain_line_is_all_music():
    assert aside(notes(*tune()), PPQ) == frozenset()
    assert aside(notes((0, 4, 60)), PPQ) == frozenset()  # one note is music
    assert aside([], PPQ) == frozenset()


def test_short_notes_far_below_the_music_are_key_switches():
    line = notes((0, 0.1, 24), *tune(), (8, 0.1, 26), (12, 0.1, 24))
    assert aside(line, PPQ) == {0, 17, 18}


def test_short_notes_far_above_the_music_are_key_switches_too():
    line = notes(*tune(low=30), (4, 0.1, 72), (9, 0.1, 74))  # a contrabass with its switches above it
    assert aside(line, PPQ) == {16, 17}


def test_an_octave_leap_is_music():
    line = notes(*[(i, 1, 48 if i % 2 else 60) for i in range(16)])  # nothing between the two, but only an octave
    assert aside(line, PPQ) == frozenset()


def test_two_registers_that_both_have_their_time_are_music():
    line = notes(*[(i, 1, 28 if i % 2 else 43) for i in range(16)])  # more than an octave apart, half the time each
    assert aside(line, PPQ) == frozenset()
    long_low = notes((0, 16, 31), *tune(low=67))  # a held bass under a tune, two octaves down
    assert aside(long_low, PPQ) == frozenset()


def test_a_low_note_put_at_the_very_beginning_to_hold_the_place_is_no_music():
    line = notes((0, 0.5, 48), *tune(low=60, start=8))  # only an octave below, but alone at 0 and a rest after it
    assert aside(line, PPQ) == {0}
    two = notes((0, 0.25, 36), (0, 0.25, 48), *tune(low=64, start=4))
    assert aside(two, PPQ) == {0, 1}


def test_a_piece_that_begins_low_and_goes_straight_on_is_music():
    assert aside(notes((0, 1, 48), *tune(low=60, start=1)), PPQ) == frozenset()  # no rest after it
    assert aside(notes((0, 2, 55), (0, 2, 62), (0, 2, 71), (0, 2, 79), *tune(low=72, start=8)), PPQ) == frozenset()  # a chord
    assert aside(notes((0, 1, 55), *tune(low=62, start=8)), PPQ) == frozenset()  # not an octave below what follows
    assert aside(notes((4, 0.5, 48), *tune(low=60, start=12)), PPQ) == frozenset()  # not at the beginning


def test_a_note_without_length_is_no_music():
    line = notes(*tune(), (3, 0, 70))
    assert aside(line, PPQ) == {16}


def test_a_track_of_nothing_but_low_notes_is_left_to_the_instruments_range():
    assert aside(notes((0, 0.1, 24), (4, 0.1, 26), (8, 0.1, 24)), PPQ) == frozenset()
