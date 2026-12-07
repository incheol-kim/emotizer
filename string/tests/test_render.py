import numpy as np
import pytest

from helpers import make_midi
from string_emotizer.midi_io import parse_midi
from string_emotizer.project import INTENSITIES, default_state
from string_emotizer.render import GRID_HZ, render
from string_emotizer.render.split import INTENSITY, apply_intensity, split

VIOLA = [(0, 8, 60, 80), (9, 3, 62, 80)]


def quartet(viola=VIOLA):
    """Four tracks at 120 (a beat is half a second): two phrases with a rest of half a second between."""
    return parse_midi(make_midi([
        {"name": "Violin 1", "notes": [(0, 2, 72, 80), (2, 2, 74, 80), (4, 4, 76, 80), (9, 3, 72, 80)]},
        {"name": "Violin 2", "notes": [(0, 4, 67, 80), (4, 4, 69, 80), (9, 3, 65, 80)]},
        {"name": "Viola", "notes": viola},
        {"name": "Cello", "notes": [(0, 8, 48, 80), (9, 3, 50, 80)]},
    ]))


def state_of(doc, uses, intensity="normal"):
    """The file's state with the tracks named in `uses` on ({"1": "EV"}: track 1 uses E and V) and the others off."""
    state = default_state(doc)
    state.intensity = intensity
    for id, track in state.tracks.items():
        track.on = id in uses
        track.use = {a: a in uses.get(id, "") for a in "EMV"}
    return state


def travel(events):
    """How far a curve moves: the sum of its steps."""
    values = [value for _, value in events]
    return sum(abs(b - a) for a, b in zip(values, values[1:]))


def spread(events):
    values = [value for _, value in events]
    return max(values) - min(values)


def test_a_track_outside_the_dynamics_group_does_not_move_the_others_e():
    uses = {"1": "EV", "2": "EV", "3": "V"}
    a = render(quartet(), state_of(quartet(), uses))
    b = render(quartet(viola=[(1, 1, 55, 80), (6, 2, 57, 80)]), state_of(quartet(), uses))
    assert a["1"]["E"] == b["1"]["E"] and a["2"]["E"] == b["2"]["E"]
    assert a["1"]["V"] != b["1"]["V"]  # the vibrato is computed with track 3
    assert set(a["1"]) == {"E", "V"} and set(a["3"]) == {"V"} and "4" not in a


def test_a_track_inside_the_dynamics_group_does_move_the_others():
    uses = {"1": "E", "3": "E"}
    a = render(quartet(), state_of(quartet(), uses))
    b = render(quartet(viola=[(1, 1, 55, 80), (6, 2, 57, 80)]), state_of(quartet(), uses))
    assert a["1"]["E"] != b["1"]["E"]


def test_only_e_and_only_m_are_the_same_curve():
    doc = quartet()
    assert render(doc, state_of(doc, {"1": "E"}))["1"] == {"E": render(doc, state_of(doc, {"1": "M"}))["1"]["M"]}


def test_with_both_m_moves_less_than_the_combined_curve():
    doc = quartet()
    both = render(doc, state_of(doc, {"1": "EM"}))["1"]
    one = render(doc, state_of(doc, {"1": "M"}))["1"]
    assert set(both) == {"E", "M"}
    assert travel(both["M"]) < travel(one["M"])
    assert both["E"] != one["M"]


def test_stronger_means_a_wider_range():
    doc = quartet()
    spreads = [spread(render(doc, state_of(doc, {"1": "E"}, intensity))["1"]["E"]) for intensity in INTENSITIES]
    assert spreads == sorted(spreads) and len(set(spreads)) == 5
    def deepest(intensity):
        state = state_of(doc, {"1": "V"})
        state.vibrato_intensity = intensity
        return max(v for _, v in render(doc, state)["1"]["V"])

    depths = [deepest(intensity) for intensity in INTENSITIES]
    assert depths == sorted(depths) and len(set(depths)) == 5


def test_twice_is_the_same():
    doc = quartet()
    state = state_of(doc, {"1": "EMV", "2": "EMV", "3": "EMV", "4": "EMV"})
    assert render(doc, state) == render(doc, state)


def test_freezing_changes_nothing_of_what_is_computed():
    doc = quartet()
    state = state_of(doc, {"1": "EMV", "2": "EMV"})
    plain = render(doc, state)
    state.tracks["1"].freeze["M"] = True
    assert render(doc, state) == plain


def test_values_and_ticks_are_in_range():
    doc = quartet()
    for lanes in render(doc, state_of(doc, {"1": "EMV", "2": "EMV", "3": "EMV", "4": "EMV"})).values():
        for events in lanes.values():
            ticks = [tick for tick, _ in events]
            assert events and all(isinstance(v, int) and 0 <= v <= 127 for _, v in events)
            assert ticks == sorted(set(ticks)) and ticks[0] >= 0 and ticks[-1] <= doc.length + doc.ppq


def test_the_first_event_is_not_after_the_first_note():
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(2, 4, 72, 80)]},
                                {"name": "Cello", "notes": [(0, 6, 48, 80)]}]))
    made = render(doc, state_of(doc, {"1": "EMV", "2": "EMV"}))
    for id, first_note in (("1", 960), ("2", 0)):
        for events in made[id].values():
            assert events[0][0] <= first_note


def test_short_notes_get_no_vibrato():
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(beat * 0.5, 0.4, 72 + beat % 3, 80) for beat in range(16)]}]))
    events = render(doc, state_of(doc, {"1": "V"}))["1"]["V"]
    assert [value for _, value in events] == [0]


def test_a_long_note_gets_vibrato_after_a_moment():
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 8, 72, 80)]}]))  # four seconds
    events = render(doc, state_of(doc, {"1": "V"}))["1"]["V"]
    assert events[0] == (0, 0)  # none at the start of the note
    first_vibrato = next(tick for tick, value in events if value > 0)
    assert 0.05 * 960 <= first_vibrato <= 0.2 * 960  # a moment: about a tenth of a second
    assert max(value for _, value in events) > 45


@pytest.mark.parametrize("uses", [{}, {"1": "", "2": ""}])
def test_nothing_in_use_gives_nothing(uses):
    doc = quartet()
    assert render(doc, state_of(doc, uses)) == {}


def test_a_removed_track_is_not_rendered():
    doc = quartet()
    state = state_of(doc, {"1": "E", "2": "E"})
    state.tracks["2"].removed = True
    assert set(render(doc, state)) == {"1"}


def test_split_multiplies_back():
    t = np.arange(0, 12, 1 / GRID_HZ)
    combined = 0.5 + 0.1 * np.sin(2 * np.pi * t / 6) + 0.03 * np.sin(2 * np.pi * t * 1.5)
    sounding = np.ones_like(t, dtype=bool)
    m, e = split(combined, sounding, 1 / GRID_HZ)
    assert np.allclose(m * e / 0.8, combined, atol=0.02)
    assert np.ptp(m) < np.ptp(combined)  # M is the slow part
    assert np.all((m >= 0) & (m <= 1) & (e >= 0) & (e <= 1))


def test_e_closes_the_sound_and_m_does_not():
    t = np.arange(0, 12, 1 / GRID_HZ)
    sounding = (t < 5) | (t > 7)
    combined = np.where(sounding, 0.6, 0.0)
    m, e = split(combined, sounding, 1 / GRID_HZ)
    assert e[(t > 5.5) & (t < 6.5)].max() == 0  # in the rest E is shut
    assert m.min() > 0.5  # M stays where the music is


def test_intensity_names_and_their_order():
    assert list(INTENSITY) == list(INTENSITIES)
    assert INTENSITY["normal"] == 1.0
    assert list(INTENSITY.values()) == sorted(INTENSITY.values())


def test_a_named_strength_stands_at_its_factors_share_of_the_largest():
    from string_emotizer.project import STRENGTHS

    largest = INTENSITY["extreme"]
    assert STRENGTHS == {name: round(factor / largest, 2) for name, factor in INTENSITY.items()}


def test_a_named_strength_draws_exactly_as_its_name_did():
    # The names keep what they drew before there were numbers: the same factor, to the last bit,
    # whether a strength is said by its name or by the number its name stands at.
    from string_emotizer.project import STRENGTHS
    from string_emotizer.render.split import factor_of

    for name, factor in INTENSITY.items():
        assert factor_of(name) == factor and factor_of(STRENGTHS[name]) == factor


def test_between_two_names_a_strength_draws_between_them_and_nothing_at_nothing():
    from string_emotizer.render.split import factor_of

    assert factor_of(0) == 0.0
    assert INTENSITY["normal"] < factor_of(0.6) < INTENSITY["aggressive"]
    grid = np.linspace(0, 1, 101)
    factors = np.array([factor_of(float(value)) for value in grid])
    assert np.all(np.diff(factors) > 0)  # the further the slider, the stronger, without a step back
    # ... and, but for the rounding of the five places, in proportion: 1 is extreme, a half is half of it
    assert np.abs(factors - grid * INTENSITY["extreme"]).max() < 0.012


def test_a_strength_of_nothing_is_a_level_line_and_no_vibrato():
    curve = np.array([0.2, 0.5, 0.8, 0.5])
    sounding = np.ones(4, dtype=bool)
    assert np.allclose(apply_intensity(curve, sounding, 0.0, around_mean=True), 0.5)
    assert np.allclose(apply_intensity(curve, sounding, 0.0, around_mean=False), 0.0)


def test_a_render_at_a_number_lies_between_the_renders_at_the_names_around_it():
    doc = quartet()
    low, between, high = (spread(render(doc, state_of(doc, {"1": "E"}, strength))["1"]["E"]) for strength in ("normal", 0.63, "aggressive"))
    assert low < between < high
    # the name and the number it stands at are the same render
    assert render(doc, state_of(doc, {"1": "EMV"}, "aggressive")) == render(doc, state_of(doc, {"1": "EMV"}, 0.74))


def test_normal_leaves_a_middling_curve_as_it_is():
    curve = np.linspace(0.2, 0.8, 50)
    sounding = np.ones(50, dtype=bool)
    assert np.allclose(apply_intensity(curve, sounding, "normal", around_mean=True), curve)


def test_intensity_around_the_mean_keeps_the_mean_and_stays_inside():
    curve = np.concatenate([np.full(50, 0.3), np.full(50, 0.7)])
    sounding = np.ones(100, dtype=bool)
    strong = apply_intensity(curve, sounding, "extreme", around_mean=True)
    assert strong[0] < 0.3 and strong[-1] > 0.7
    assert 0 <= strong.min() and strong.max() <= 1
    assert strong.mean() == pytest.approx(0.5, abs=0.02)


def test_intensity_from_zero_keeps_nothing_at_nothing():
    curve = np.array([0.0, 0.2, 0.5])
    sounding = np.ones(3, dtype=bool)
    weak = apply_intensity(curve, sounding, "subtle", around_mean=False)
    assert weak[0] == 0 and np.allclose(weak[1:], [0.08, 0.2])
    strong = apply_intensity(curve, sounding, "extreme", around_mean=False)
    assert strong[0] == 0 and strong[2] > 0.9 and strong.max() <= 1


# --- what the review of stage 1 found -------------------------------------------------------------

def test_no_event_after_the_last_note():
    doc = quartet()
    for id, lanes in render(doc, state_of(doc, {"1": "EMV", "2": "EMV"})).items():
        track = next(t for t in doc.tracks if t.id == id)
        end = max(note.tick + note.dur for note in track.notes)
        assert all(events[-1][0] <= end for events in lanes.values())


@pytest.mark.parametrize("start", [0.0, 0.11, 0.37, 1.003, 2.9, 7.77])
def test_a_note_of_just_the_shortest_length_gets_no_vibrato_wherever_it_begins(start):
    # 0.22 seconds is 0.44 beats at 120; where the note begins must not decide it
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(start * 2 + i * 2, 0.44, 72, 80) for i in range(6)]}]))
    assert [value for _, value in render(doc, state_of(doc, {"1": "V"}))["1"]["V"]] == [0]


# --- what the review of the page, the server and the engine found ---------------------------------

@pytest.mark.parametrize("change", ["off", "removed", "vibrato only"])
def test_a_longer_track_outside_the_group_changes_nothing(change):
    longer = [(0, 8, 60, 80), (9, 11, 62, 80)]  # its last note rings four seconds past the others' end
    uses = {"1": "EMV", "2": "EMV", "3": "EMV"}
    results = []
    for viola in (VIOLA, longer):
        doc = quartet(viola=viola)
        state = state_of(doc, uses)
        if change == "off":
            state.tracks["3"].on = False
        elif change == "removed":
            state.tracks["3"].removed = True
        else:
            state.tracks["3"].use = {"E": False, "M": False, "V": True}
        results.append(render(doc, state))
    a, b = results
    for id in "12":
        assert a[id]["E"] == b[id]["E"] and a[id]["M"] == b[id]["M"]
        if change != "vibrato only":
            assert a[id]["V"] == b[id]["V"]


# --- a library of its own for each track -------------------------------------------------------------

def test_a_tracks_curves_are_written_for_its_library():
    from string_emotizer.measure import Response

    doc = parse_midi(make_midi([{"name": "Violin 1", "notes": [(0, 8, 72, 80), (8, 8, 76, 80)]},
                                {"name": "Violin 2", "notes": [(0, 8, 64, 80), (8, 8, 67, 80)]},
                                {"name": "Cello", "notes": [(0, 16, 48, 80)]}]))
    state = default_state(doc)
    plain = render(doc, state)
    state.tracks["1"].library = "Upper"
    state.tracks["3"].library = "Nobody measured this"
    half_up = [min(127, 64 + value // 2) for value in range(128)]  # everything written into the upper half
    report = {}
    made = render(doc, state, report, responses={"Upper": Response({"violin": {"E": list(range(128)), "M": half_up, "V": half_up}})})
    assert made["2"] == plain["2"] and made["3"] == plain["3"]  # generic, and one that is not measured: as they are meant
    assert made["1"]["E"] == plain["1"]["E"]
    for a in ("M", "V"):
        meant, written = [value for _, value in plain["1"][a]], [value for _, value in made["1"][a]]
        assert min(written) == pytest.approx(64 + min(meant) / 2, abs=1) and max(written) == pytest.approx(64 + max(meant) / 2, abs=1)
    assert min(value for _, value in made["1"]["V"]) == 64  # where no vibrato is meant, the library's lowest is written
    assert report["unmeasured"] == ["Nobody measured this"]


# --- the strength of the vibrato, apart from that of E and M ----------------------------------------

def test_the_vibrato_is_as_strong_as_it_is_told_whatever_e_and_m_are():
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(i * 2, 2, 72 + i % 4, 80) for i in range(8)]}]))

    def lanes(dynamics, vibrato):
        state = state_of(doc, {"1": "EMV"}, dynamics)
        state.vibrato_intensity = vibrato
        return render(doc, state)["1"]

    usual = lanes("normal", "normal")
    shallow, deep = lanes("normal", "subtle"), lanes("normal", "extreme")
    assert shallow["E"] == usual["E"] == deep["E"] and shallow["M"] == usual["M"] == deep["M"]
    assert max(v for _, v in shallow["V"]) < max(v for _, v in usual["V"]) < max(v for _, v in deep["V"])
    strong = lanes("extreme", "normal")
    assert strong["V"] == usual["V"] and strong["E"] != usual["E"]


def slow(doc, uses, **settings):
    state = state_of(doc, uses)
    for name, value in settings.items():
        setattr(state, name, value)
    return render(doc, state)


def value_at(doc, events, second):
    """What a curve says at a moment: the last value at or before it."""
    tick = doc.tempo.ticks(second)
    return [value for at, value in events if at <= tick][-1]


def test_attack_and_release_in_the_middle_are_the_render_as_it_was():
    uses = {"1": "EMV", "2": "EM", "4": "E"}
    assert slow(quartet(), uses, attack=0.5, release=0.5) == render(quartet(), state_of(quartet(), uses))


def test_a_slow_attack_begins_the_long_notes_lower_and_leaves_the_vibrato_alone():
    doc, uses = quartet(), {"1": "EV", "4": "EV"}
    plain, drawn = render(doc, state_of(doc, uses)), slow(doc, uses, attack=1.0)
    # The cello's two notes are four and one and a half seconds long, the second after a rest (at 4.5 s).
    assert value_at(doc, drawn["4"]["E"], 4.5) < value_at(doc, plain["4"]["E"], 4.5) - 10
    assert value_at(doc, drawn["4"]["E"], 0.0) < value_at(doc, plain["4"]["E"], 0.0) - 10
    assert abs(value_at(doc, drawn["4"]["E"], 3.0) - value_at(doc, plain["4"]["E"], 3.0)) <= 1  # the middle is as it was
    assert drawn["1"]["V"] == plain["1"]["V"] and drawn["4"]["V"] == plain["4"]["V"]


def test_a_slow_release_ends_a_phrase_lower():
    doc, uses = quartet(), {"4": "E"}
    plain, drawn = render(doc, state_of(doc, uses)), slow(doc, uses, release=1.0)
    assert drawn["4"]["E"][-1][1] < plain["4"]["E"][-1][1] - 5
    assert abs(value_at(doc, drawn["4"]["E"], 1.0) - value_at(doc, plain["4"]["E"], 1.0)) <= 1


def test_with_e_and_m_the_beginning_of_a_note_is_es_alone():
    # How a note is begun and ended is detail: E takes all of it. M, the large flow (the layer the
    # instrument plays, its timbre), is where it was, so the notes still reach their level.
    doc, uses = quartet(), {"4": "EM"}
    plain, drawn = render(doc, state_of(doc, uses)), slow(doc, uses, attack=1.0, release=1.0)
    assert drawn["4"]["M"] == plain["4"]["M"]
    assert value_at(doc, plain["4"]["E"], 4.5) - value_at(doc, drawn["4"]["E"], 4.5) > 10
    assert abs(value_at(doc, drawn["4"]["E"], 2.0) - value_at(doc, plain["4"]["E"], 2.0)) <= 1
    fast = slow(doc, uses, attack=0.0, release=0.0)
    assert fast["4"]["M"] == plain["4"]["M"] and fast["4"]["E"] != plain["4"]["E"]


def test_the_stand_in_engine_takes_attack_and_release_too(monkeypatch):
    from string_emotizer.render import model
    monkeypatch.setattr(model, "available", lambda folder=None: False)
    doc, uses = quartet(), {"4": "E"}
    plain, drawn = render(doc, state_of(doc, uses)), slow(doc, uses, attack=1.0)
    assert plain["4"]["E"] != drawn["4"]["E"]


# --- another tempo than the file's ------------------------------------------------------------------

def test_at_the_files_own_tempo_the_render_is_as_it_was():
    doc, uses = quartet(), {"1": "EMV", "4": "EV"}
    assert slow(doc, uses, bpm=None) == render(doc, state_of(doc, uses))
    assert slow(doc, uses, bpm=120) == render(doc, state_of(doc, uses))  # (the quartet is at 120)


def test_at_a_slower_tempo_the_notes_are_longer_ones_and_are_drawn_as_such():
    # Eight notes of half a beat. At 240 beats a minute each lasts an eighth of a second: too short
    # for a vibrato. At 30 each lasts a second, and has one. The curves are written at the file's
    # ticks either way, to its end and no further.
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(i / 2, 0.5, 72 + i % 3, 80) for i in range(8)]}], tempos=[(0, 240)]))
    uses = {"1": "EV"}
    quick, slower = render(doc, state_of(doc, uses)), slow(doc, uses, bpm=30)
    assert max(value for _, value in quick["1"]["V"]) == 0
    assert max(value for _, value in slower["1"]["V"]) > 20
    assert slower["1"]["E"] != quick["1"]["E"]
    for lanes in (quick, slower):
        for events in lanes["1"].values():
            assert 0 <= events[0][0] and events[-1][0] <= doc.length
