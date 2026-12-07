import numpy as np
import pytest

from string_emotizer.tempo import TempoMap


def test_seconds_across_a_tempo_change():
    tempo = TempoMap(480, ((0, 500_000), (960, 1_000_000)))  # 120 bpm, then 60 bpm at beat 2
    assert tempo.seconds(960) == pytest.approx(1.0)
    assert tempo.seconds(1440) == pytest.approx(2.0)
    assert tempo.ticks(2.0) == pytest.approx(1440)
    assert list(tempo.seconds(np.array([0, 480, 1440]))) == pytest.approx([0.0, 0.5, 2.0])


def test_ticks_of_an_array_of_seconds():
    tempo = TempoMap(480, ((0, 500_000), (960, 1_000_000)))
    assert list(tempo.ticks(np.array([0.0, 0.5, 1.0, 3.0]))) == pytest.approx([0, 480, 960, 1920])


def test_made_from_changes_in_any_order_the_later_of_a_tick_wins():
    tempo = TempoMap.of(480, [(960, 1_000_000), (0, 250_000), (0, 500_000)])
    assert tempo.changes == ((0, 500_000), (960, 1_000_000))


def test_without_a_tempo_it_is_120():
    assert TempoMap.of(480, []).changes == ((0, 500_000),)
    assert TempoMap.of(480, [(480, 1_000_000)]).changes == ((0, 500_000), (480, 1_000_000))


# --- another tempo than the file's ------------------------------------------------------------------

def test_the_tempo_a_file_begins_with_in_beats_a_minute():
    assert TempoMap(480, ((0, 500_000),)).bpm == 120
    assert TempoMap(480, ((0, 1_000_000), (960, 500_000))).bpm == 60
    assert TempoMap.of(480, [(960, 250_000)]).bpm == 120  # (a file that says nothing at its start begins at 120)


def test_another_tempo_scales_every_change_in_proportion():
    tempo = TempoMap(480, ((0, 500_000), (960, 1_000_000)))  # 120, then 60 at beat 2
    slower = tempo.at_bpm(60)
    assert slower.changes == ((0, 1_000_000), (960, 2_000_000)) and slower.ppq == 480
    assert slower.bpm == 60
    assert slower.seconds(1440) == pytest.approx(2 * tempo.seconds(1440))
    assert tempo.at_bpm(240).changes == ((0, 250_000), (960, 500_000))


def test_the_files_own_tempo_is_the_file_as_it_is():
    tempo = TempoMap(480, ((0, 500_000), (960, 1_000_000)))
    assert tempo.at_bpm(None) is tempo
    assert tempo.at_bpm(120) is tempo
    # a tempo that is the file's own to the hundredth it is shown with is the file's own
    odd = TempoMap(480, ((0, 899_999),))  # 66.666740... beats a minute, shown as 66.67
    assert odd.at_bpm(66.67) is odd


def test_a_tempo_is_written_in_whole_microseconds_within_what_a_file_can_hold():
    assert TempoMap(480, ((0, 500_000),)).at_bpm(97).changes == ((0, 618_557),)  # 60,000,000 / 97 = 618,556.7
    assert TempoMap(480, ((0, 500_000),)).at_bpm(96).changes == ((0, 625_000),)
    # a half goes up, the same in the page (Python's round would go to the even number)
    assert TempoMap(480, ((0, 500_000), (480, 5),)).at_bpm(240).changes == ((0, 250_000), (480, 3))
    slowest = TempoMap(480, ((0, 500_000), (480, 16_000_000))).at_bpm(60)
    assert slowest.changes == ((0, 1_000_000), (480, 16_777_215))  # (three bytes hold no more)
    fastest = TempoMap(480, ((0, 500_000), (480, 1))).at_bpm(900)
    assert fastest.changes[1] == (480, 1)  # (and no less than one)


@pytest.mark.parametrize("bpm", [0, -10, 4.9, 1000, float("nan"), float("inf")])
def test_a_tempo_outside_what_is_played_is_refused(bpm):
    with pytest.raises(ValueError):
        TempoMap(480, ((0, 500_000),)).at_bpm(bpm)
