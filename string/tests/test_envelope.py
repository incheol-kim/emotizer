"""The attack and the release: how a note's beginning and end are drawn, by what the note is."""

import numpy as np
import pytest

from string_emotizer.render.envelope import NEUTRAL, shaped

HZ = 50


def grid(seconds: float) -> np.ndarray:
    return np.arange(int(round(seconds * HZ)) + 1) / HZ


def at(t: np.ndarray, curve: np.ndarray, second: float) -> float:
    return float(curve[int(round(second * HZ))])


def notes(*spans) -> np.ndarray:
    return np.array(spans, dtype=float).reshape(-1, 2)


def flat(t: np.ndarray, level: float = 0.6) -> np.ndarray:
    return np.full(len(t), level)


# One long note after silence, from second 1 to second 5.
ALONE = notes((1, 5))
# Four long notes with no rest between them.
LEGATO = notes((1, 3), (3, 5), (5, 7), (7, 9))


def test_in_the_middle_nothing_is_changed():
    t = grid(10)
    curve = 0.5 + 0.2 * np.sin(t)
    assert np.array_equal(shaped(t, curve, LEGATO, NEUTRAL, NEUTRAL), curve)
    assert np.array_equal(shaped(t, curve, LEGATO), curve)


def test_a_track_without_notes_is_left_as_it_is():
    t = grid(2)
    assert np.array_equal(shaped(t, flat(t), notes(), 1.0, 1.0), flat(t))
    assert np.array_equal(shaped(t, flat(t), None, 1.0, 1.0), flat(t))


def test_a_slow_attack_begins_a_long_note_low_and_arrives_where_the_curve_was():
    t = grid(6)
    out = shaped(t, flat(t), ALONE, attack=1.0)
    assert at(t, out, 1.0) < 0.6 * 0.65  # deep
    inside = out[int(1.0 * HZ):int(3.0 * HZ) + 1]
    assert np.all(np.diff(inside) >= -1e-12)  # drawn up, never down again
    assert at(t, out, 3.0) == pytest.approx(0.6)  # the second half of the note is as it was
    assert np.allclose(out[int(3.0 * HZ):int(5.0 * HZ)], 0.6)


def test_the_slower_the_attack_the_deeper_and_the_longer():
    t = grid(6)
    some, most = shaped(t, flat(t), ALONE, attack=0.75), shaped(t, flat(t), ALONE, attack=1.0)
    assert at(t, most, 1.0) < at(t, some, 1.0) < 0.6

    def arrived(curve):  # seconds after the note began at which it is back within a hundredth
        return float(t[np.flatnonzero((t >= 1.0) & (curve > 0.6 - 0.006))[0]] - 1.0)

    assert arrived(most) > arrived(some) > 0.2


def test_short_notes_are_left_alone_however_slow():
    t = grid(4)
    quick = notes(*[(1 + 0.25 * i, 1.25 + 0.25 * i) for i in range(8)])
    out = shaped(t, flat(t), quick, attack=1.0, release=1.0)
    sounding = (t >= 1.05) & (t <= 2.9)
    assert np.allclose(out[sounding], 0.6)


def test_a_note_of_middling_length_takes_less_than_a_long_one():
    t = grid(8)
    middling, long = notes((1, 1.8)), notes((1, 4))
    assert at(t, shaped(t, flat(t), long, attack=1.0), 1.0) < at(t, shaped(t, flat(t), middling, attack=1.0), 1.0) < 0.6
    # ... and is back at its level by its middle, so that it is not made softer as a whole
    assert at(t, shaped(t, flat(t), middling, attack=1.0), 1.4) == pytest.approx(0.6)


def test_a_note_that_follows_another_is_dipped_less_than_one_after_a_rest():
    t = grid(10)
    out = shaped(t, flat(t), LEGATO, attack=1.0)
    first, joined = at(t, out, 1.0), at(t, out, 3.0)
    assert first < joined < 0.6 * 0.9


def test_a_joined_note_begins_without_a_step():
    # The note before comes down to where the next one begins: a controller that falls at the
    # very moment a note begins is heard as a fault.
    t = grid(10)
    out = shaped(t, flat(t), LEGATO, attack=1.0, release=1.0)
    assert np.abs(np.diff(out)).max() < 0.03
    assert at(t, out, 2.98) < 0.6 * 0.9  # already down just before the note


def test_a_note_arrived_at_from_quick_ones_keeps_more_of_its_beginning():
    t = grid(8)
    after_long = notes((1, 3), (3, 6))
    after_quick = notes((2.4, 2.55), (2.55, 2.7), (2.7, 2.85), (2.85, 3), (3, 6))
    assert at(t, shaped(t, flat(t), after_quick, attack=1.0), 3.0) > at(t, shaped(t, flat(t), after_long, attack=1.0), 3.0)


def test_where_the_line_is_loud_the_dip_is_shallower():
    t = grid(14)
    curve = np.where(t < 7, 0.35, 0.8)
    line = notes((1, 4), (8, 11))
    out = shaped(t, curve, line, attack=1.0)
    assert at(t, out, 1.0) / 0.35 < at(t, out, 8.0) / 0.8 < 1


def test_a_note_held_under_others_is_hardly_dented():
    t = grid(8)
    under = notes((1, 7), (3, 5))  # a long note, and one that begins and ends while it sounds
    alone = notes((3, 5))
    assert 0.6 - at(t, shaped(t, flat(t), under, attack=1.0), 3.0) < 0.5 * (0.6 - at(t, shaped(t, flat(t), alone, attack=1.0), 3.0))


def test_the_notes_of_a_chord_are_one_beginning():
    t = grid(6)
    chord = notes((1, 5), (1.004, 5), (1.008, 4.99))
    assert np.allclose(shaped(t, flat(t), chord, attack=1.0, release=1.0), shaped(t, flat(t), ALONE, attack=1.0, release=1.0), atol=0.01)


def test_a_slow_release_lets_a_note_before_a_rest_die_away():
    t = grid(6)
    out = shaped(t, flat(t), ALONE, release=1.0)
    assert at(t, out, 4.98) < 0.6 * 0.8
    tail = out[int(3.0 * HZ):int(5.0 * HZ)]
    assert np.all(np.diff(tail) <= 1e-12)
    assert np.allclose(out[int(1.0 * HZ):int(3.0 * HZ)], 0.6)  # the first half is as it was


def test_the_release_goes_less_deep_than_the_attack():
    t = grid(6)
    begun = at(t, shaped(t, flat(t), ALONE, attack=1.0), 1.0)
    ended = at(t, shaped(t, flat(t), ALONE, release=1.0), 5.0)
    assert begun < ended < 0.6


def test_the_slower_the_release_the_earlier_it_begins():
    t = grid(6)
    some, most = shaped(t, flat(t), ALONE, release=0.75), shaped(t, flat(t), ALONE, release=1.0)

    def leaves(curve):  # the second at which the note begins to fall
        return float(t[np.flatnonzero((t > 1.5) & (curve < 0.6 - 0.006))[0]])

    assert leaves(most) < leaves(some) < 5.0
    assert at(t, most, 4.98) < at(t, some, 4.98)


def test_a_note_that_is_followed_at_once_tapers_less_than_one_before_a_rest():
    t = grid(10)
    out = shaped(t, flat(t), LEGATO, release=1.0)
    assert at(t, out, 8.98) < at(t, out, 4.98) <= 0.6


def test_a_fast_attack_begins_higher_and_goes_no_higher_than_the_note_does():
    t = grid(6)
    # A note that swells in: from 0.4 to 0.6 over its first half second.
    curve = 0.4 + 0.2 * np.clip((t - 1.0) / 0.5, 0, 1)
    out = shaped(t, curve, ALONE, attack=0.0)
    assert 0.4 + 0.1 < at(t, out, 1.0) <= 0.6
    assert out.max() <= 0.6 + 1e-12
    assert np.all(out >= curve - 1e-12)
    half = shaped(t, curve, ALONE, attack=0.25)
    assert at(t, curve, 1.0) < at(t, half, 1.0) < at(t, out, 1.0)


def test_a_fast_release_holds_longer_and_ends_less_low():
    t = grid(6)
    # A note that fades over its last second, from 0.6 to 0.4.
    curve = 0.6 - 0.2 * np.clip((t - 4.0) / 1.0, 0, 1)
    out = shaped(t, curve, ALONE, release=0.0)
    assert at(t, out, 4.5) > at(t, curve, 4.5) + 0.05  # held
    assert at(t, curve, 5.0) < at(t, out, 5.0) < 0.6  # less low, but it still falls
    assert out.max() <= 0.6 + 1e-12
    # ... and what is left of the fall comes later, so it is steeper
    assert (at(t, out, 5.0) - at(t, out, 4.8)) < (at(t, curve, 5.0) - at(t, curve, 4.8))


def test_fast_and_slow_meet_in_the_middle():
    # Just beside the middle hardly anything happens, to either side.
    t = grid(10)
    curve = 0.5 + 0.1 * np.sin(2 * t)
    for attack, release in ((0.52, 0.5), (0.48, 0.5), (0.5, 0.52), (0.5, 0.48)):
        assert np.abs(shaped(t, curve, LEGATO, attack, release) - curve).max() < 0.02


@pytest.mark.parametrize("attack", [0.0, 0.3, 0.5, 0.8, 1.0])
@pytest.mark.parametrize("release", [0.0, 0.5, 1.0])
def test_the_curve_stays_a_curve(attack, release):
    # Notes of every kind, a curve that touches both ends of the range.
    t = grid(30)
    curve = np.clip(0.5 + 0.6 * np.sin(1.3 * t) + 0.1 * np.sin(11 * t), 0, 1)
    starts = np.array([0.5, 0.6, 0.9, 1.0, 1.1, 3.0, 3.0, 6.5, 6.6, 9.0, 9.2, 15.0, 15.05, 22.0, 28.0])
    lengths = np.array([0.1, 0.3, 0.1, 0.1, 1.9, 3.5, 0.2, 0.05, 2.4, 6.0, 0.3, 7.0, 0.02, 5.9, 2.0])
    out = shaped(t, curve, np.column_stack([starts, starts + lengths]), attack, release)
    assert out.shape == curve.shape and np.all(np.isfinite(out))
    assert out.min() >= 0 and out.max() <= 1


def test_the_same_notes_give_the_same_curve_in_whatever_order_they_are_said():
    t = grid(10)
    curve = 0.5 + 0.2 * np.sin(t)
    assert np.array_equal(shaped(t, curve, LEGATO[::-1], 0.9, 0.8), shaped(t, curve, LEGATO, 0.9, 0.8))


@pytest.mark.parametrize("value", [-0.1, 1.1, float("nan")])
def test_what_is_not_between_fast_and_slow_is_refused(value):
    t = grid(2)
    with pytest.raises(ValueError):
        shaped(t, flat(t), ALONE, attack=value)
    with pytest.raises(ValueError):
        shaped(t, flat(t), ALONE, release=value)


def test_a_short_note_between_two_long_ones_stays_in_their_dip():
    # The long note before comes down to where the long note after begins; the quick note
    # between them passes through that place, it does not jump up to its level and back.
    t = grid(10)
    line = notes((1, 4), (4, 4.25), (4.25, 8))
    out = shaped(t, flat(t), line, attack=1.0, release=1.0)
    assert at(t, out, 4.12) < 0.6 - 0.02
    assert np.abs(np.diff(out)).max() < 0.03


@pytest.mark.parametrize("attack, release", [(1.0, 1.0), (0.0, 0.0)])
def test_in_a_long_rest_the_curve_is_the_engines_again(attack, release):
    # What was done to the end of one note and to the beginning of the next does not lie on
    # the seconds of silence between them.
    t = grid(11)
    curve = 0.6 - 0.2 * np.clip((t - 2.0) / 1.0, 0, 1) + 0.2 * np.clip((t - 8.0) / 0.5, 0, 1)  # fades at 3, swells in at 8
    out = shaped(t, curve, notes((1, 3), (8, 10)), attack, release)
    assert at(t, out, 2.9) != pytest.approx(at(t, curve, 2.9)) and at(t, out, 8.05) != pytest.approx(at(t, curve, 8.05))
    assert np.allclose(out[int(4.0 * HZ):int(7.0 * HZ)], curve[int(4.0 * HZ):int(7.0 * HZ)])
    assert np.abs(np.diff(out)).max() < 0.03


def test_what_a_fast_release_keeps_is_not_dropped_as_the_next_note_begins():
    # Two notes that meet in a valley: the first ends less low, and the second begins from
    # there. It does not begin high and fall at once, which would be heard as an accent.
    t = grid(10)
    curve = 0.8 - 0.3 * np.clip((t - 4.0) / 1.0, 0, 1) + 0.2 * np.clip((t - 5.0) / 1.0, 0, 1)
    out = shaped(t, curve, notes((1, 5), (5, 9)), release=0.0)
    assert at(t, out, 5.0) > 0.5 + 0.1
    assert at(t, out, 5.0) - at(t, out, 5.1) < 0.03
    assert np.abs(np.diff(out)).max() < 0.03


def test_a_fast_attack_is_come_up_to_gently_by_the_note_before():
    # Two notes that meet in a valley: the second begins higher, and the first does not jump
    # up to it in its last instant.
    t = grid(10)
    curve = 0.8 - 0.2 * np.clip((t - 4.0) / 1.0, 0, 1) + 0.2 * np.clip((t - 5.0) / 0.6, 0, 1)
    out = shaped(t, curve, notes((1, 5), (5, 9)), attack=0.0)
    assert at(t, out, 5.0) > 0.6 + 0.1
    assert at(t, out, 5.0) - at(t, out, 4.9) < 0.06
