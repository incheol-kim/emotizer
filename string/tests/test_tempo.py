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
