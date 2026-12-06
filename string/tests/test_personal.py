"""A style of one's own: what is read from the owner's files, and the numbers made of it."""

import dataclasses
import json
from pathlib import Path

import numpy as np
import pytest

from helpers import make_midi
from string_emotizer import personal
from string_emotizer.midi_io import parse_midi, write_midi
from string_emotizer.personal import PersonalError
from string_emotizer.project import DEFAULT_CC, apply_render, default_state
from string_emotizer.render import render
from string_emotizer.render.features import FEATURES, FRAME_HZ
from string_emotizer.render.style import GENERAL, Style

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def drawn_by(style: Style, folder: Path, pieces=("grieg-aases-death",)) -> Path:
    """Material as a hand with that style would have left it: the pieces rendered by the engine
    with those numbers, E, M and V on every string track."""
    folder.mkdir(parents=True, exist_ok=True)
    for piece in pieces:
        data = (SAMPLES / f"{piece}.mid").read_bytes()
        doc = parse_midi(data)
        state = default_state(doc)
        for track in state.tracks.values():
            track.freeze = {a: False for a in "EMV"}
        state.lanes = apply_render(state, render(doc, state, style=style))
        (folder / f"{piece}.mid").write_bytes(write_midi(data, state))
    return folder


def wave(low, high, beats=32, every=0.25):
    """A controller curve that swells and falls between two values, a point every `every` beats."""
    return [(i * every, int(round(low + (high - low) * (0.5 - 0.5 * np.cos(i * every * np.pi / 4))))) for i in range(int(beats / every) + 1)]


def small_piece(cc_of_first=None):
    return make_midi([
        {"name": "Violin 1", "notes": [(i * 2, 2, 72 + i % 5, 80) for i in range(16)], "cc": cc_of_first or {}},
        {"name": "Viola", "notes": [(i * 4, 4, 60, 80) for i in range(8)]},  # no curve of its own
        {"name": "Flute", "notes": [(0, 32, 84, 80)], "cc": {1: wave(10, 100)}},  # not a string
    ])


def test_only_string_tracks_with_a_curve_are_read(tmp_path):
    (tmp_path / "a.mid").write_bytes(small_piece({1: wave(40, 100)}))
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.MID").write_bytes(small_piece({11: wave(50, 120), 21: wave(0, 80)}))
    (tmp_path / "broken.mid").write_bytes(b"not a midi file")
    (tmp_path / "notes.txt").write_text("not looked at")
    curves, read, skipped = personal.collect(tmp_path, DEFAULT_CC)
    assert [(curve.file, curve.track) for curve in curves] == [("a.mid", "Violin 1"), ("sub/b.MID", "Violin 1")]
    assert read == ["a.mid", "sub/b.MID"] and [name for name, _ in skipped] == ["broken.mid"]
    only_m, e_and_v = curves
    assert only_m.e is None and only_m.v is None and np.allclose(only_m.combined, only_m.m)
    assert 0.3 < only_m.combined.min() < 0.36 and 0.75 < only_m.combined.max() < 0.8
    assert e_and_v.m is None and np.allclose(e_and_v.combined, e_and_v.e) and e_and_v.v.max() > 0.6
    assert only_m.rows.shape == (len(only_m.combined), len(FEATURES)) and only_m.family == "violin"


def test_e_and_m_together_are_one_curve(tmp_path):
    (tmp_path / "a.mid").write_bytes(small_piece({1: wave(60, 100), 11: wave(90, 110, every=0.5)}))
    curve = personal.collect(tmp_path, DEFAULT_CC)[0][0]
    on = curve.sounding
    reference = np.median(curve.e[on])
    assert np.allclose(curve.combined[on], np.clip(curve.m[on] * curve.e[on] / reference, 0, 1))


def test_other_controller_numbers_are_read_when_they_are_given(tmp_path):
    (tmp_path / "a.mid").write_bytes(small_piece({2: wave(30, 90)}))
    assert personal.collect(tmp_path, DEFAULT_CC)[0] == []
    assert len(personal.collect(tmp_path, {"E": 11, "M": 2, "V": 21})[0]) == 1


def test_with_nothing_to_learn_from_it_says_so(tmp_path):
    with pytest.raises(PersonalError) as refused:
        personal.learn(tmp_path, DEFAULT_CC)
    assert refused.value.kind == "no_material"
    assert personal.material_folder(tmp_path).is_dir()  # the folder to put files into is there from now on
    (personal.material_folder(tmp_path) / "a.mid").write_bytes(small_piece())  # strings, but nobody drew a curve
    with pytest.raises(PersonalError) as refused:
        personal.learn(tmp_path, DEFAULT_CC)
    assert refused.value.kind == "no_material"
    assert personal.status(tmp_path)["rule"] is None


@pytest.fixture(scope="module")
def learned(tmp_path_factory):
    """What is learned from material drawn with the general numbers, and from material drawn by
    a hand of its own: higher, narrower, with a deeper vibrato that begins sooner, a slower M and
    a lower E."""
    own = dataclasses.replace(GENERAL, level=(0.75, 0.70, 0.66, 0.65), range=(0.18, 0.15, 0.07, 0.14),
                              vibrato_depth=1.5, vibrato_delay=0.3, flow_seconds=3.0, e_reference=0.65)
    found = {}
    for name, style in (("general", GENERAL), ("own", own)):
        home = tmp_path_factory.mktemp(name)
        drawn_by(style, personal.material_folder(home))
        found[name] = (home, personal.learn(home, DEFAULT_CC))
    return found


def test_the_numbers_of_the_hand_are_found(learned):
    general, own = learned["general"][1]["style"], learned["own"][1]["style"]
    # material drawn with the general numbers gives about the general numbers back
    assert np.allclose(general["level"][:2], GENERAL.level[:2], atol=0.06)
    assert general["vibrato_depth"] == pytest.approx(1.0, abs=0.1) and general["vibrato_delay"] == pytest.approx(1.0, abs=0.2)
    assert general["e_reference"] == pytest.approx(0.8, abs=0.03) and general["flow_seconds"] == pytest.approx(1.0, abs=0.3)
    # and the hand of its own is told from it
    assert own["level"][0] > general["level"][0] + 0.08
    assert own["range"][0] < 0.75 * general["range"][0]
    assert own["vibrato_depth"] == pytest.approx(1.5, abs=0.2) and own["vibrato_delay"] < 0.6
    assert own["flow_seconds"] > general["flow_seconds"] + 0.6 and own["e_reference"] == pytest.approx(0.65, abs=0.04)


def test_what_was_learned_is_kept_and_becomes_the_style_of_a_render(learned):
    home, note = learned["own"]
    assert json.loads((home / "personal" / "style.json").read_text(encoding="utf-8")) == note
    status = personal.status(home)
    assert status["rule"]["style"] == note["style"] and status["rule"]["material"]["files"] == 1
    assert status["folder"] == str(personal.material_folder(home))
    style = personal.style_for(home, "rule")
    assert style.level == tuple(note["style"]["level"]) and style.vibrato_depth == note["style"]["vibrato_depth"]
    assert style.model is None and personal.style_for(home, "neural").model == home / "personal"
    assert personal.style_for(home, "off") == GENERAL
    assert personal.style_for(home / "nobody", "rule") == GENERAL  # nothing learned: the general numbers


def test_how_much_material_there_is_decides_whether_a_model_can_be_trained(learned, monkeypatch):
    home, note = learned["own"]
    material = note["material"]
    assert material["tracks"] == 5 and material["minutes"] > 10 and note["enough"] is False  # one piece is not enough
    assert personal.status(home)["neural"] == {"enough": False, "ready": False, "trained": None, "can_train": True}
    monkeypatch.setattr(personal, "ENOUGH_MINUTES", 10)
    monkeypatch.setattr(personal, "ENOUGH_FILES", 1)
    assert personal.learn(home, DEFAULT_CC)["enough"] is True
    assert personal.status(home)["neural"]["enough"] is True


def test_examples_for_a_model_are_stretches_of_the_curves_between_their_low_and_high(learned):
    home, _ = learned["own"]
    curves, _, _ = personal.collect(personal.material_folder(home), DEFAULT_CC)
    examples = personal.examples(curves)
    assert len(examples) > 40
    width = int(personal.WINDOW * FRAME_HZ)
    travel, wide = FEATURES.index("style_travel"), FEATURES.index("style_width")
    for rows, target, weight, file in examples:
        assert rows.shape == (len(target), len(FEATURES)) and len(target) <= width and file == "grieg-aases-death.mid"
        assert target.min() == 0 and target.max() == 1
        assert set(np.unique(weight)) <= {np.float32(0.3), np.float32(1.0)}
        assert rows[0, travel] > 0 and rows[0, wide] > 0 and np.all(rows[:, wide] == rows[0, wide])  # how lively this stretch is


def test_key_switches_in_the_material_are_not_learned_from(tmp_path):
    notes = [(0, 0.1, 24, 80), *[(4 + i * 2, 2, 72 + i % 5, 80) for i in range(14)], (10, 0.1, 26, 80)]
    (tmp_path / "a.mid").write_bytes(make_midi([{"name": "Violin 1", "notes": notes, "cc": {1: wave(40, 100)}}]))
    curve = personal.collect(tmp_path, DEFAULT_CC)[0][0]
    assert len(curve.line.starts) == 14 and curve.line.pitches.min() == 72
    assert not curve.sounding[:int(1.9 * FRAME_HZ)].any()  # nothing sounds before the music begins at beat 4


# --- what a fresh reviewer found ----------------------------------------------------------------------

GOOD = {"level": [0.6, 0.55, 0.5, 0.5], "range": [0.3, 0.3, 0.2, 0.2], "liveliness": [0.34, 0.22], "e_reference": 0.8,
        "flow_seconds": 1.0, "vibrato_depth": 1.0, "vibrato_delay": 1.0}


@pytest.mark.parametrize("spoil", [
    lambda s: s.update(level=[0.6, 0.5, 0.5]),
    lambda s: s.update(level="1234"),
    lambda s: s.update(range=[0.3, float("nan"), 0.2, 0.2]),
    lambda s: s.update(level=[0.6, 0.55, 0.5, 7]),
    lambda s: s.update(flow_seconds=1e7),
    lambda s: s.update(e_reference=0),
    lambda s: s.update(vibrato_depth=float("inf")),
    lambda s: s.update(liveliness=[0.3]),
    lambda s: s.pop("vibrato_delay"),
])
def test_a_style_file_somebody_damaged_is_not_drawn_by(tmp_path, spoil):
    style = dict(GOOD)
    spoil(style)
    (tmp_path / "personal").mkdir()
    (tmp_path / "personal" / "style.json").write_text(json.dumps({"style": style}))
    assert personal.style_for(tmp_path, "rule") == GENERAL and personal.has_style(tmp_path) is False
    assert personal.status(tmp_path)["rule"] is None


def test_a_style_that_was_learned_counts_as_one_even_when_it_is_the_general_one(tmp_path):
    (tmp_path / "personal").mkdir()
    general = {"level": list(GENERAL.level), "range": list(GENERAL.range), "liveliness": list(GENERAL.liveliness),
               "e_reference": GENERAL.e_reference, "flow_seconds": GENERAL.flow_seconds, "vibrato_depth": 1.0, "vibrato_delay": 1.0}
    (tmp_path / "personal" / "style.json").write_text(json.dumps({"style": general}))
    assert personal.has_style(tmp_path) is True and personal.style_for(tmp_path, "rule") == GENERAL
    assert personal.has_style(tmp_path / "nobody") is False


def test_what_a_model_is_judged_on_is_neither_learned_from_nor_used_to_choose_it():
    def of_file(place, count):  # (the rows say which file they are of)
        return [(np.full((4, 2), place), np.zeros(4), np.ones(4), f"{place:02d}.mid")] * count

    examples = [e for place in range(10) for e in of_file(place, 3)]
    learn, watch, judge = personal.set_aside(examples)
    files = [{int(rows[0, 0]) for rows, _, _ in part} for part in (learn, watch, judge)]
    assert files[1] == {2, 7} and files[2] == {4, 9} and files[0] == {0, 1, 3, 5, 6, 8}
    assert len(learn) == 18 and len(watch) == len(judge) == 6
    assert personal.set_aside(of_file(0, 30) + of_file(1, 30)) is None  # too few files to set any aside honestly
