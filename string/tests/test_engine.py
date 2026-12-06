"""The engine with its model: what it must do whatever the model has learned."""

import numpy as np
import pytest

from helpers import make_midi
from string_emotizer.midi_io import parse_midi
from string_emotizer.project import default_state, groups
from string_emotizer.render import model, render
from string_emotizer.render.engine import intents
from string_emotizer.render.features import FEATURES

MELODY = [(i, 1, pitch, 80) for i, pitch in enumerate([72, 74, 76, 77, 79, 77, 76, 74, 72, 74, 76, 79, 81, 79, 77, 76])]


def quartet():
    return parse_midi(make_midi([
        {"name": "Violin 1", "notes": MELODY},
        {"name": "Violin 2", "notes": [(0, 8, 64, 70), (8, 8, 65, 70)]},
        {"name": "Viola", "notes": [(0, 8, 60, 70), (8, 8, 62, 70)]},
        {"name": "Cello", "notes": [(0, 8, 48, 70), (8, 8, 43, 70)]},
    ]))


def made(doc, state=None):
    state = state or default_state(doc)
    return intents(doc, state, *groups(state))


def test_the_model_is_there_and_was_made_for_these_features():
    assert model.available()
    rows = np.zeros((40, len(FEATURES)), dtype=np.float32)
    shape = model.shape(rows)
    assert shape.shape == (40,) and 0 <= shape.min() and shape.max() <= 1


def test_every_track_gets_curves_between_0_and_1_from_just_before_its_first_note_to_its_last():
    doc = quartet()
    for id, intent in made(doc).items():
        assert intent.t[0] == 0 and intent.t[-1] <= 8.0 + 1e-9  # sixteen beats at 120
        assert len(intent.t) == len(intent.combined) == len(intent.vibrato) == len(intent.sounding)
        assert 0 <= intent.combined.min() and intent.combined.max() <= 1
        assert 0 <= intent.vibrato.min() and intent.vibrato.max() <= 1


def test_the_melody_stands_above_the_voices_held_under_it():
    intent = made(quartet())
    middle = slice(100, 300)  # seconds 2 to 6: away from the piece's ends
    assert intent["1"].combined[middle].mean() > intent["2"].combined[middle].mean() + 0.03


def test_the_melody_gets_more_vibrato_than_the_bass_on_notes_as_long():
    doc = parse_midi(make_midi([
        {"name": "Violin 1", "notes": [(0, 8, 76, 80), (8, 8, 79, 80)]},
        {"name": "Violin 2", "notes": MELODY},
        {"name": "Viola", "notes": [(0, 8, 60, 70), (8, 8, 62, 70)]},
        {"name": "Contrabass", "notes": [(0, 8, 36, 80), (8, 8, 31, 80)]},
    ]))
    intent = made(doc)
    assert intent["1"].vibrato.max() > intent["4"].vibrato.max() * 1.3
    assert intent["4"].vibrato.max() > 0.04  # the bass still has some


def test_a_long_notes_vibrato_begins_soon_at_a_third_and_grows_slowly():
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 8, 72, 80)]}]))  # four seconds
    intent = made(doc)["1"]
    begun = np.argmax(intent.vibrato > 0)
    assert 0.05 <= intent.t[begun] <= 0.15  # players begin within a tenth of a second
    assert intent.vibrato[begun] == pytest.approx(intent.vibrato.max() / 3, rel=0.15)
    # ... but take their time to the whole depth: the longer the note, the longer
    whole = intent.t[np.argmax(intent.vibrato >= intent.vibrato.max() * 0.97)]
    assert 0.5 <= whole <= 1.0
    assert intent.vibrato[-1] < intent.vibrato.max() * 0.3  # nearly gone at the note's end


def deepest(notes, name="Violin"):
    """The deepest vibrato of a track that plays `notes` alone."""
    return float(made(parse_midi(make_midi([{"name": name, "notes": notes}])))["1"].vibrato.max())


def test_a_note_of_half_a_second_has_a_vibrato_worth_the_name():
    # (players vibrate on more than half of such notes; the rules once gave them a wisp)
    assert deepest([(0, 1, 72, 80)]) > 0.4 * deepest([(0, 4, 72, 80)])
    assert deepest([(0, 0.4, 72, 80)]) == 0  # a fifth of a second: none


def test_the_lowest_string_played_open_has_no_vibrato():
    for name, lowest in (("Violin", 55), ("Viola", 48), ("Cello", 36)):
        assert deepest([(0, 4, lowest, 80)], name) == 0, name  # no finger on the string
        assert deepest([(0, 4, lowest + 1, 80)], name) > 0.1, name


def test_vibrato_is_wider_high_up_the_instrument():
    assert deepest([(0, 4, 91, 80)]) > 1.5 * deepest([(0, 4, 62, 80)])


def test_the_double_bass_has_little_vibrato():
    assert 0 < deepest([(0, 4, 40, 80)], "Contrabass") < 0.5 * deepest([(0, 4, 52, 80)], "Cello")


def test_a_track_of_key_switches_alone_gets_a_single_value():
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 4, 24, 100)]}, {"name": "Cello", "notes": [(0, 4, 48, 80)]}]))
    lanes = render(doc, default_state(doc))
    assert all(len(events) == 1 for events in lanes["1"].values())
    assert len(lanes["2"]["E"]) > 3


def test_without_the_model_file_the_stand_in_renders(monkeypatch):
    monkeypatch.setattr(model, "available", lambda: False)
    doc = quartet()
    lanes = render(doc, default_state(doc))
    assert set(lanes) == {"1", "2", "3", "4"} and len(lanes["1"]["E"]) > 5


def test_a_model_made_for_other_features_is_not_used(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(model, "NOTE", tmp_path / "dynamics.json")
    (tmp_path / "dynamics.json").write_text(json.dumps({"features": ["something", "else"], "frame_hz": 20}))
    model.forget()
    try:
        assert model.available() is False
    finally:
        monkeypatch.undo()
        model.forget()
    assert model.available()


def test_notes_barely_long_enough_do_not_flutter():
    # sixteenths at 50 (0.3 s): just over the shortest note that may have vibrato; a wisp of it on
    # every note would be a flutter of tiny values
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(i * 0.25, 0.25, 72 + i % 5, 80) for i in range(24)]}], tempos=[(0, 50)]))
    assert made(doc)["1"].vibrato.max() == 0
    # eighths at 72 (0.42 s): players vibrate on one such note in four, the rules lightly on all
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(i * 0.5, 0.5, 72 + i % 5, 80) for i in range(24)]}], tempos=[(0, 72)]))
    light = made(doc)["1"].vibrato.max()
    # at a second there is a whole one
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(i, 1, 72 + i % 5, 80) for i in range(12)]}], tempos=[(0, 60)]))
    assert 0.1 < light < 0.6 * made(doc)["1"].vibrato.max()


def test_where_the_models_curve_stands_is_known_and_widens_it_within_reason():
    from string_emotizer.render.engine import shape_gain

    standing = model.standing()
    assert set(standing) >= {"mean", "low", "high", "drawn_low", "drawn_high"}
    assert standing["low"] < standing["mean"] < standing["high"]
    assert 1.0 <= shape_gain() <= 2.0


def test_a_render_can_report_the_roles_it_gave():
    doc = quartet()
    report = {}
    render(doc, default_state(doc), report)
    assert set(report["roles"]) == {"1", "2", "3", "4"}
    first = report["roles"]["1"]
    assert first[0] == [0, "main_melody"]  # [tick, role]: from there on, until the next entry
    assert all(a[0] < b[0] and a[1] != b[1] for a, b in zip(first, first[1:]))
    assert report["roles"]["4"][0][1] == "bass"
    assert render(doc, default_state(doc)) == render(doc, default_state(doc), {})  # asking for it changes nothing


def test_vibrato_carries_through_notes_that_are_joined_and_starts_anew_after_a_rest():
    joined = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80), (4, 4, 74, 80)]}]))   # two seconds each, no gap
    apart = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 3, 72, 80), (4, 4, 74, 80)]}]))    # half a second of rest
    for doc, carried in ((joined, True), (apart, False)):
        intent = made(doc)["1"]
        just_after = intent.vibrato[(intent.t >= 2.02) & (intent.t <= 2.12)]  # the second note has just begun
        assert bool(just_after.min() > 0.05) is carried
    # the joined note still eases at the change and grows again: it is not one flat stretch
    intent = made(joined)["1"]
    assert intent.vibrato[(intent.t >= 2.02) & (intent.t <= 2.12)].max() < intent.vibrato.max() * 0.6


def test_the_tempo_the_model_is_told_is_the_tempo_of_the_moment():
    from string_emotizer.render.engine import beat_seconds_at

    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 16, 72, 80)]}], tempos=[(0, 120), (8, 60)]))
    t = np.array([0.0, 3.9, 4.1, 10.0])  # the tempo changes after four seconds
    assert list(beat_seconds_at(doc, t)) == pytest.approx([0.5, 0.5, 1.0, 1.0])


def test_a_model_file_that_cannot_be_read_is_not_used(tmp_path, monkeypatch):
    import shutil

    shutil.copy(model.NOTE, tmp_path / "dynamics.json")
    (tmp_path / "dynamics.onnx").write_bytes(b"this is no model")
    monkeypatch.setattr(model, "NOTE", tmp_path / "dynamics.json")
    monkeypatch.setattr(model, "FILE", tmp_path / "dynamics.onnx")
    model.forget()
    try:
        assert model.available() is False
        doc = quartet()
        assert len(render(doc, default_state(doc))["1"]["E"]) > 5  # the stand-in drew
    finally:
        monkeypatch.undo()
        model.forget()
    assert model.available()


# --- one player or a section --------------------------------------------------------------------------

def concerto(solo_until=40):
    """A solo violin over four sections. The sections play for 40 beats (20 seconds); the solo
    plays a tune of quarter and half notes until `solo_until`."""
    tune = [(i * 2, 2, 76 + [0, 2, 4, 5, 7, 5, 4, 2, 0, -1][i % 10], 90) for i in range(solo_until // 2)]
    return parse_midi(make_midi([
        {"name": "Solo Violin", "notes": tune},
        {"name": "Violins 1", "notes": [(i, 1, 72 + [0, 2, 4, 2][i % 4], 70) for i in range(40)]},
        {"name": "Violas", "notes": [(i * 4, 4, 60 + i % 3, 70) for i in range(10)]},
        {"name": "Celli", "notes": [(i * 4, 4, 48 + i % 2 * 5, 70) for i in range(10)]},
        {"name": "Contrabasses", "notes": [(i * 4, 4, 36 + i % 2 * 5, 70) for i in range(10)]},
    ]))


def with_contrast(doc, contrast, solo=None):
    state = default_state(doc)
    state.solo_contrast = contrast
    if solo is not None:
        for track in state.tracks.values():
            track.solo = solo
    return state


def travel(intent):
    """How far a curve moves, a sample to the next, where notes sound."""
    both = intent.sounding[1:] & intent.sounding[:-1]
    return np.abs(np.diff(intent.combined))[both].mean()


def test_without_a_difference_players_and_sections_are_drawn_alike():
    doc = quartet()
    players, sections = made(doc, with_contrast(doc, 0.0, True)), made(doc, with_contrast(doc, 0.0, False))
    for id in players:
        assert np.array_equal(players[id].combined, sections[id].combined)
        assert np.array_equal(players[id].vibrato, sections[id].vibrato)


def test_sections_among_themselves_are_drawn_as_ever_whatever_the_difference():
    doc = quartet()
    plain, asked = made(doc, with_contrast(doc, 0.0, False)), made(doc, with_contrast(doc, 1.0, False))
    for id in plain:
        assert np.array_equal(plain[id].combined, asked[id].combined)
        assert np.array_equal(plain[id].vibrato, asked[id].vibrato)


def test_players_among_themselves_move_more_than_sections_do():
    doc = quartet()
    sections, players = made(doc, with_contrast(doc, 1.0, False)), made(doc, with_contrast(doc, 1.0, True))
    for id in ("1", "2"):
        on = sections[id].sounding
        assert np.ptp(players[id].combined[on]) > 1.15 * np.ptp(sections[id].combined[on])
    assert players["1"].vibrato.max() > 1.1 * sections["1"].vibrato.max()


def test_a_solo_among_sections_stands_out_and_the_sections_give_way():
    doc = concerto()
    assert [track.solo for track in default_state(doc).tracks.values()] == [True, False, False, False, False]
    plain, asked = made(doc, with_contrast(doc, 0.0)), made(doc, with_contrast(doc, 1.0))
    on = plain["1"].sounding
    assert asked["1"].combined[on].mean() > plain["1"].combined[on].mean() + 0.02
    assert asked["1"].combined[on].std() > 1.05 * plain["1"].combined[on].std()
    assert travel(asked["1"]) > 1.5 * travel(plain["1"])  # the single notes are shaped more
    assert asked["1"].vibrato.max() > 1.2 * plain["1"].vibrato.max()
    for id in ("2", "3", "4"):
        on = plain[id].sounding
        assert asked[id].combined[on].mean() < plain[id].combined[on].mean() - 0.01


def test_a_solo_among_sections_is_bolder_than_one_among_other_players():
    doc = concerto()
    among_sections = made(doc, with_contrast(doc, 1.0))
    state = with_contrast(doc, 1.0, True)  # the same notes, everybody a single player
    among_players = made(doc, state)
    on = among_sections["1"].sounding
    assert among_sections["1"].combined[on].std() > 1.05 * among_players["1"].combined[on].std()


def test_half_the_difference_is_between_none_and_all():
    doc = concerto()
    none, half, all_of_it = (made(doc, with_contrast(doc, c))["1"] for c in (0.0, 0.5, 1.0))
    on = none.sounding
    assert none.combined[on].std() < half.combined[on].std() < all_of_it.combined[on].std()


def test_sections_give_way_only_while_the_solo_plays():
    doc = concerto(solo_until=12)  # the solo stops after 6 of the 20 seconds
    plain, asked = made(doc, with_contrast(doc, 0.0))["2"], made(doc, with_contrast(doc, 1.0))["2"]
    late, early = plain.t > 14, (plain.t > 1) & (plain.t < 5)
    assert np.allclose(plain.combined[late], asked.combined[late], atol=0.02)
    assert asked.combined[early].mean() < plain.combined[early].mean() - 0.01


def test_a_solo_under_sections_is_drawn_as_the_melody_would_be_and_the_roles_stay():
    # a solo cello sings under first violins that move more and stand on top
    doc = parse_midi(make_midi([
        {"name": "Violins 1", "notes": [(i / 2, 0.5, 76 + [0, 2, 4, 5, 7, 5, 4, 2][i % 8], 70) for i in range(64)]},
        {"name": "Violas", "notes": [(i * 4, 4, 60 + i % 3, 70) for i in range(8)]},
        {"name": "Solo Cello", "notes": [(i * 2, 2, 50 + [0, 2, 3, 5, 7, 5, 3, 2][i % 8], 90) for i in range(16)]},
        {"name": "Contrabasses", "notes": [(i * 4, 4, 38 + i % 2 * 5, 70) for i in range(8)]},
    ]))
    roles, cello = {}, {}
    for contrast in (0.0, 1.0):
        report = {}
        state = with_contrast(doc, contrast)
        render(doc, state, report)
        roles[contrast], cello[contrast] = report["roles"], made(doc, state)["3"]
    assert roles[0.0] == roles[1.0] and {role for _, role in roles[0.0]["3"]} == {"sub_melody"}
    on = cello[0.0].sounding
    # the melody's level instead of the second voice's (0.05 higher), and above that as a solo is
    assert cello[1.0].combined[on].mean() > cello[0.0].combined[on].mean() + 0.08


# --- a style of one's own ---------------------------------------------------------------------------

def test_a_style_moves_the_levels_the_widths_and_the_vibrato():
    from string_emotizer.render.style import GENERAL, Style
    import dataclasses

    doc = quartet()
    state = default_state(doc)
    usual = intents(doc, state, *groups(state), style=GENERAL)
    assert all(np.array_equal(usual[id].combined, made(doc)[id].combined) for id in usual)
    higher = intents(doc, state, *groups(state), style=dataclasses.replace(GENERAL, level=(0.8, 0.7, 0.6, 0.6)))
    assert higher["1"].combined.mean() > usual["1"].combined.mean() + 0.1
    wider = intents(doc, state, *groups(state), style=dataclasses.replace(GENERAL, range=(0.6, 0.5, 0.3, 0.5)))
    assert np.ptp(wider["1"].combined) > 1.3 * np.ptp(usual["1"].combined)
    deeper = intents(doc, state, *groups(state), style=dataclasses.replace(GENERAL, vibrato_depth=1.5))
    assert deeper["2"].vibrato.max() == pytest.approx(min(1.0, 1.5 * usual["2"].vibrato.max()), rel=0.02)
    sooner = intents(doc, state, *groups(state), style=dataclasses.replace(GENERAL, vibrato_delay=0.0))
    first = np.searchsorted(usual["2"].t, 0.2)
    assert sooner["2"].vibrato[first] > usual["2"].vibrato[first]


def test_a_style_with_a_model_of_its_own_uses_it_and_one_without_the_file_the_general_one(tmp_path):
    import dataclasses
    import shutil
    from string_emotizer.render.style import GENERAL

    doc = quartet()
    state = default_state(doc)
    usual = intents(doc, state, *groups(state))
    missing = intents(doc, state, *groups(state), style=dataclasses.replace(GENERAL, model=tmp_path / "none"))
    assert np.array_equal(missing["1"].combined, usual["1"].combined)
    shutil.copy(model.FILE, tmp_path / "dynamics.onnx")
    shutil.copy(model.NOTE, tmp_path / "dynamics.json")
    report = {}
    own = intents(doc, state, *groups(state), report, style=dataclasses.replace(GENERAL, model=tmp_path))
    assert np.allclose(own["1"].combined, usual["1"].combined) and report["model"] == "personal"


def test_nothing_is_drawn_for_a_note_that_only_holds_the_place():
    doc = parse_midi(make_midi([{"name": "Cello", "notes": [(0, 0.5, 36, 80), *[(8 + i, 1, 50 + i % 5, 80) for i in range(8)]]}]))
    intent = made(doc)["1"]
    assert intent.t[0] == pytest.approx(4.0 - 0.25)  # a quarter of a second before the music, which begins at beat 8
    lanes = render(doc, default_state(doc))["1"]
    assert min(tick for tick, _ in lanes["E"]) >= 480 * 7
