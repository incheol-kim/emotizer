import numpy as np

from string_emotizer.curves import to_events
from string_emotizer.tempo import TempoMap

AT_120 = TempoMap(480, ((0, 500_000),))  # a second is 960 ticks


def test_a_ramp():
    times = np.arange(0, 2.0001, 0.01)
    events = to_events(times, times / 2, AT_120)
    ticks = [tick for tick, _ in events]
    values = [value for _, value in events]
    assert len(events) <= 128
    assert ticks == sorted(set(ticks))  # ever later
    assert all(a != b for a, b in zip(values, values[1:]))  # no value twice in a row
    assert events[0] == (0, 0) and events[-1] == (1920, 127)
    assert values == sorted(values)


def test_a_flat_curve_is_one_event():
    times = np.arange(1.0, 3.0, 0.01)
    assert to_events(times, np.full_like(times, 0.5), AT_120) == [(960, 64)]


def test_values_are_clipped_to_the_controllers_range():
    events = to_events(np.array([0.0, 0.5, 1.0]), np.array([-0.3, 0.5, 1.7]), AT_120)
    assert events == [(0, 0), (480, 64), (960, 127)]


def test_ticks_follow_the_tempo():
    tempo = TempoMap(480, ((0, 500_000), (960, 1_000_000)))  # 60 bpm from beat 2: a second is 480 ticks there
    events = to_events(np.array([0.0, 1.0, 2.0, 3.0]), np.array([0.0, 0.25, 0.5, 0.75]), tempo)
    assert [tick for tick, _ in events] == [0, 960, 1440, 1920]


def test_of_several_samples_on_one_tick_the_last_is_kept():
    slow = TempoMap(1, ((0, 1_000_000),))  # one tick a second
    events = to_events(np.array([0.0, 0.1, 0.2, 1.0]), np.array([0.0, 0.2, 0.4, 1.0]), slow)
    assert events == [(0, 51), (1, 127)]


def test_nothing_gives_nothing():
    assert to_events(np.array([]), np.array([]), AT_120) == []


def test_a_value_that_stood_for_a_while_is_said_again_before_it_changes():
    # nothing for two seconds, then a rise: joined by lines, the points must not draw a slope across the wait
    times = np.arange(0, 3.0001, 0.02)
    values = np.where(times < 2.0, 0.0, (times - 2.0))
    events = to_events(times, values, AT_120)
    assert events[0] == (0, 0)
    assert events[1][1] == 0 and 1880 <= events[1][0] <= 1930  # the last moment before the rise (2 s is tick 1920)
    assert events[2][1] > 0 and events[2][0] - events[1][0] <= 40
    ticks = [tick for tick, _ in events]
    assert ticks == sorted(set(ticks))


def test_a_short_stand_is_not_said_again():
    times = np.arange(0, 1.0001, 0.02)
    values = np.where(times < 0.1, 0.2, 0.2 + (times - 0.1) * 0.5)  # a tenth of a second, then it moves
    events = to_events(times, values, AT_120)
    assert events[0] == (0, 25) and events[1][1] != 25  # no second point for the short stand
