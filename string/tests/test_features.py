import numpy as np
import pytest

from helpers import make_midi
from string_emotizer.meter import bar_starts
from string_emotizer.midi_io import parse_midi
from string_emotizer.render.features import FEATURES, FRAME_HZ, frame_features, musical_notes, phrases_of


def rows_of(starts, ends, pitches, family="violin", role="main_melody", length=4.0, bars=(0.0, 2.0, 4.0), beat=0.5):
    t, rows = frame_features(starts, ends, pitches, family=family, role=role, length=length, bar_starts=bars,
                             beat_seconds=beat)
    return t, {name: rows[:, place] for place, name in enumerate(FEATURES)}


def at(t, seconds):
    return int(round(seconds * FRAME_HZ))


def test_a_row_for_every_twentieth_of_a_second():
    t, rows = frame_features([1.0], [3.0], [72], family="violin", role="pad", length=4.0, bar_starts=[0.0],
                             beat_seconds=0.5)
    assert rows.shape == (81, len(FEATURES)) and rows.dtype == np.float32
    assert t[0] == 0 and t[-1] == pytest.approx(4.0) and t[1] - t[0] == pytest.approx(1 / FRAME_HZ)
    assert len(set(FEATURES)) == len(FEATURES)


def test_inside_a_note():
    t, f = rows_of([1.0], [3.0], [72])
    assert list(f["sounding"][[at(t, 0.95), at(t, 1.0), at(t, 2.95), at(t, 3.0)]]) == [0, 1, 1, 0]
    middle = at(t, 2.0)
    assert f["place_in_note"][middle] == pytest.approx(0.5)
    assert f["since_onset"][middle] == pytest.approx(np.log1p(1.0))
    assert f["to_end"][middle] == pytest.approx(np.log1p(1.0))
    assert f["note_length"][middle] == pytest.approx(np.log1p(2.0))
    assert f["notes_together"][middle] == pytest.approx(0.25)


def test_in_a_rest_the_distance_to_the_notes_around():
    t, f = rows_of([1.0], [3.0], [72])
    before, after = at(t, 0.5), at(t, 3.5)
    assert f["until_next_note"][before] == pytest.approx(np.log1p(0.5))
    assert f["since_last_note"][before] == pytest.approx(np.log1p(30))  # no note yet
    assert f["since_last_note"][after] == pytest.approx(np.log1p(0.5), abs=1e-5)
    assert f["until_next_note"][after] == pytest.approx(np.log1p(30))
    assert f["since_onset"][before] == 0 and f["place_in_note"][after] == 0


def test_pitch_is_held_through_rests_and_measured_from_the_mean_and_the_lowest_string():
    t, f = rows_of([0.0, 2.0], [1.0, 3.0], [67, 79])  # mean 73, the violin's lowest note is 55
    assert f["pitch_from_mean"][at(t, 0.5)] == pytest.approx(-0.5)
    assert f["pitch_from_mean"][at(t, 1.5)] == pytest.approx(-0.5)  # in the rest: the note before
    assert f["pitch_from_mean"][at(t, 2.5)] == pytest.approx(0.5)
    assert f["pitch_in_range"][at(t, 2.5)] == pytest.approx(24 / 36)
    assert f["interval_to_next"][at(t, 0.5)] == pytest.approx(1.0)
    assert f["interval_from_previous"][at(t, 2.5)] == pytest.approx(1.0)


def test_a_rest_ends_a_phrase_and_a_breath_does_not():
    assert list(phrases_of(np.array([0.0, 1.1, 2.5]), np.array([1.0, 2.0, 3.0]))) == [0, 0, 1]
    t, f = rows_of([0.0, 1.1, 2.5], [1.0, 2.0, 3.0], [72, 74, 76])
    assert f["place_in_phrase"][at(t, 1.5)] == pytest.approx(0.75)  # the first phrase is 0 to 2
    assert f["place_in_phrase"][at(t, 2.75)] == pytest.approx(0.5)
    assert f["phrase_length"][at(t, 2.75)] == pytest.approx(np.log1p(0.5))
    assert f["rest_before"][at(t, 2.75)] == pytest.approx(np.log1p(0.5))
    assert f["rest_after"][at(t, 1.5)] == pytest.approx(np.log1p(0.5))


def test_a_key_switch_below_the_instrument_is_no_note():
    starts, ends, pitches = musical_notes([0.0, 1.0], [0.5, 2.0], [24, 72], "violin")
    assert list(pitches) == [72]
    t, f = rows_of([0.0, 1.0], [0.5, 2.0], [24, 72])
    assert f["sounding"][at(t, 0.25)] == 0
    assert list(musical_notes([0.0], [1.0], [24], "bass")[2]) == [24]  # the bass's own low C


def test_of_a_chord_the_top_note_counts():
    t, f = rows_of([0.0, 0.0], [2.0, 2.0], [60, 72], family="viola")
    assert f["notes_together"][at(t, 1.0)] == pytest.approx(0.5)
    assert f["pitch_in_range"][at(t, 1.0)] == pytest.approx((72 - 48) / 36)


def test_the_bar_the_ends_of_the_piece_the_tempo_role_and_family():
    t, f = rows_of([0.0], [4.0], [72], family="cello", role="bass", length=8.0, bars=(0.0, 2.0, 4.0, 6.0, 8.0), beat=0.5)
    assert f["bar_cos"][at(t, 1.0)] == pytest.approx(-1) and f["bar_sin"][at(t, 0.5)] == pytest.approx(1)
    assert f["bar_cos"][at(t, 6.0)] == pytest.approx(1)
    assert f["from_piece_start"][at(t, 1.0)] == pytest.approx(0.25) and f["from_piece_start"][at(t, 5.0)] == 1
    assert f["to_piece_end"][at(t, 7.0)] == pytest.approx(0.25)
    assert f["tempo"][0] == pytest.approx(np.log(1.2))
    assert f["role_bass"][0] == 1 and f["role_main_melody"][0] == 0
    assert f["family_cello"][0] == 1 and f["family_violin"][0] == 0


def test_no_notes_is_rows_all_the_same():
    t, rows = frame_features([], [], [], family="violin", role="pad", length=2.0, bar_starts=[0.0], beat_seconds=0.5)
    assert rows.shape == (41, len(FEATURES)) and rows[:, FEATURES.index("sounding")].sum() == 0


def test_bars_of_a_file_with_a_change_of_metre_and_tempo():
    doc = parse_midi(make_midi([{"notes": [(0, 14, 60, 80)]}], tempos=[(0, 120), (8, 60)], time_sigs=[(0, 4, 4), (8, 3, 4)]))
    # two bars of 4/4 at 120 (two seconds each), then bars of 3/4 at 60 (three seconds each)
    assert list(bar_starts(doc)[:5]) == pytest.approx([0, 2, 4, 7, 10])
    assert bar_starts(doc)[-1] >= doc.tempo.seconds(doc.length)


def test_a_role_that_changes_from_frame_to_frame():
    roles = np.array([0] * 40 + [2] * 41)  # main_melody for two seconds, then pad
    t, rows = frame_features([0.0], [4.0], [72], family="violin", role=roles, length=4.0, bar_starts=[0.0],
                             beat_seconds=0.5)
    main, pad = rows[:, FEATURES.index("role_main_melody")], rows[:, FEATURES.index("role_pad")]
    assert list(main[[0, 39, 40, 80]]) == [1, 1, 0, 0] and list(pad[[0, 39, 40, 80]]) == [0, 0, 1, 1]


def test_how_lively_the_curve_is_to_be_is_told_in_every_row():
    from string_emotizer.render.features import DEFAULT_STYLE

    _, f = rows_of([1.0], [3.0], [72])
    assert set(f["style_travel"]) == {np.float32(DEFAULT_STYLE[0])} and set(f["style_width"]) == {np.float32(DEFAULT_STYLE[1])}
    t, rows = frame_features([1.0], [3.0], [72], family="violin", role="pad", length=4.0, bar_starts=[0.0],
                             beat_seconds=0.5, style=(0.7, 0.1))
    assert rows[0, FEATURES.index("style_travel")] == np.float32(0.7) and rows[-1, FEATURES.index("style_width")] == np.float32(0.1)


def test_the_tempo_may_change_from_frame_to_frame():
    beat = np.where(np.arange(81) < 40, 0.5, 1.0)  # 120, then 60
    t, rows = frame_features([0.0], [4.0], [72], family="violin", role="pad", length=4.0, bar_starts=[0.0], beat_seconds=beat)
    tempo = rows[:, FEATURES.index("tempo")]
    assert tempo[0] == pytest.approx(np.log(1.2)) and tempo[80] == pytest.approx(np.log(0.6))


def test_notes_above_the_instrument_are_no_music_either():
    starts, ends, pitches = musical_notes([0, 1, 2, 3], [1, 2, 3, 4], [30, 40, 60, 100], "cello")
    assert pitches.tolist() == [40, 60]  # below the low C, and above anything a cello plays
    assert musical_notes([0, 1], [1, 2], [55, 108], "violin")[2].tolist() == [55, 108]
