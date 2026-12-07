import copy

import pytest

from helpers import make_midi
from string_emotizer.midi_io import parse_midi
from string_emotizer.project import (ATTRS, DEFAULT_CC, INTENSITIES, STRENGTHS, Lane, apply_render, default_state, groups,
                                     has_own_curve)


def three_tracks(**first_track):
    """Three tracks with a note each ("1", "2", "3"), all on, nothing frozen, nothing in the file's lanes."""
    doc = parse_midi(make_midi([
        {"name": "Violin 1", "notes": [(0, 4, 72, 80)], **first_track},
        {"name": "Viola", "notes": [(0, 4, 60, 80)]},
        {"name": "Cello", "notes": [(0, 4, 48, 80)]},
    ]))
    return default_state(doc)


def rendered(**changes):
    """What an engine would hand over for three tracks: a different value for every lane."""
    made = {id: {a: [(0, 10 * int(id) + place)] for place, a in enumerate(ATTRS)} for id in "123"}
    for id, lanes in changes.items():
        made[id.lstrip("t")] = lanes
    return made


def test_the_names_the_draft_fixes():
    assert ATTRS == ("E", "M", "V")
    assert DEFAULT_CC == {"E": 11, "M": 1, "V": 21}
    assert INTENSITIES == ("subtle", "mild", "normal", "aggressive", "extreme")


def test_a_plain_file_opens_with_everything_on_and_nothing_frozen():
    state = three_tracks()
    assert state.cc == DEFAULT_CC and state.intensity == STRENGTHS["normal"]
    assert list(state.tracks) == ["1", "2", "3"]
    for track in state.tracks.values():
        assert track.on and not track.removed
        assert track.use == {"E": True, "M": True, "V": True}
        assert track.freeze == {"E": False, "M": False, "V": False}
    assert [(t.instrument, t.guessed) for t in state.tracks.values()] == [("vn1", False), ("va", False), ("vc", False)]
    assert state.lanes["1"] == {a: Lane([], "file") for a in ATTRS}


def test_an_instrument_that_was_guessed_is_marked():
    doc = parse_midi(make_midi([{"notes": [(0, 4, 40, 80)]}]))
    assert default_state(doc).tracks["1"].guessed is True


@pytest.mark.parametrize("events, own", [
    ([], False),
    ([(0, 127)], False),                 # the value a DAW sets at the start of a track
    ([(0, 100), (480, 100)], False),     # the same value again is no curve either
    ([(0, 100), (480, 64)], True),
])
def test_what_counts_as_a_curve_of_the_files_own(events, own):
    assert has_own_curve(events) is own


def test_a_file_curve_opens_frozen_and_in_use():
    state = three_tracks(cc={11: [(0, 0), (1, 100), (2, 64)], 64: [(0, 127), (1, 0)]})
    assert state.tracks["1"].freeze == {"E": True, "M": False, "V": False}
    assert state.tracks["1"].use == {"E": True, "M": True, "V": True}
    assert state.lanes["1"]["E"] == Lane([(0, 0), (480, 100), (960, 64)], "file")
    assert state.lanes["1"]["M"] == Lane([], "file")


def test_a_single_starting_value_is_no_curve():
    state = three_tracks(cc={11: [(0, 127)], 1: [(0, 0)]})
    assert state.tracks["1"].freeze == {"E": False, "M": False, "V": False}
    assert state.lanes["1"]["E"] == Lane([(0, 127)], "file")


def test_a_drum_channel_track_starts_off():
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 1, 72, 80)]},
                                {"name": "Drums", "channel": 9, "notes": [(0, 1, 36, 80)]}]))
    state = default_state(doc)
    assert [track.on for track in state.tracks.values()] == [True, False]


def test_groups_of_the_drafts_example():
    state = three_tracks()
    for id in "12":
        state.tracks[id].use = {"E": True, "M": False, "V": True}
    state.tracks["3"].use = {"E": False, "M": False, "V": True}
    assert groups(state) == (["1", "2"], ["1", "2", "3"])


def test_m_alone_puts_a_track_into_the_dynamics_group():
    state = three_tracks()
    state.tracks["1"].use = {"E": False, "M": True, "V": False}
    state.tracks["2"].use = {"E": False, "M": False, "V": False}
    assert groups(state) == (["1", "3"], ["3"])


def test_groups_leave_out_tracks_that_are_off_or_removed():
    state = three_tracks()
    state.tracks["1"].on = False
    state.tracks["2"].removed = True
    assert groups(state) == (["3"], ["3"])


def test_m_switched_off_changes_nothing_until_the_next_render():
    state = three_tracks()
    state.lanes = apply_render(state, rendered(t1={"E": [(0, 50)], "M": [(0, 60)], "V": [(0, 10)]}))
    assert state.lanes["1"]["M"] == Lane([(0, 60)], "render")

    state.tracks["1"].use["M"] = False
    assert state.lanes["1"]["M"].events == [(0, 60)]  # not yet

    state.lanes = apply_render(state, rendered(t1={"E": [(0, 90)], "V": [(0, 10)]}))
    assert state.lanes["1"]["E"] == Lane([(0, 90)], "render")  # the merged curve
    assert state.lanes["1"]["M"] == Lane([], "render")  # cleared


def test_a_frozen_lane_is_passed_by():
    state = three_tracks()
    state.lanes = apply_render(state, rendered())
    state.tracks["1"].freeze["M"] = True
    before = state.lanes["1"]["M"]

    after = apply_render(state, rendered(t1={"E": [(0, 70)], "M": [(0, 99)], "V": []}))
    assert after["1"]["M"] is before  # what was computed for M is not written
    assert after["1"]["E"] == Lane([(0, 70)], "render")  # E is the part computed for E, nothing more


def test_a_frozen_lane_of_the_file_stays_the_files():
    state = three_tracks(cc={11: [(0, 0), (1, 100)]})
    after = apply_render(state, rendered())
    assert after["1"]["E"] == Lane([(0, 0), (480, 100)], "file")
    assert after["1"]["M"].origin == "render"


def test_a_frozen_lane_stays_also_when_it_is_not_in_use():
    state = three_tracks(cc={11: [(0, 0), (1, 100)]})
    state.tracks["1"].use["E"] = False
    after = apply_render(state, rendered(t1={"M": [(0, 5)], "V": [(0, 6)]}))
    assert after["1"]["E"] == Lane([(0, 0), (480, 100)], "file")


def test_a_track_off_or_removed_is_left_alone():
    state = three_tracks()
    state.lanes = apply_render(state, rendered())
    kept = copy.deepcopy(state.lanes)
    state.tracks["1"].on = False
    state.tracks["2"].removed = True

    after = apply_render(state, {"3": {"E": [(0, 1)], "M": [(0, 2)], "V": [(0, 3)]}})
    assert after["1"] == kept["1"] and after["2"] == kept["2"]
    assert after["3"]["E"] == Lane([(0, 1)], "render")


def test_apply_render_does_not_change_the_state_it_was_given():
    state = three_tracks()
    before = copy.deepcopy(state)
    apply_render(state, rendered())
    assert state == before


def test_other_controller_numbers_can_be_given_when_a_file_is_opened():
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80)],
                                 "cc": {21: [(0, 1), (1, 2)], 2: [(0, 50), (1, 70)]}}]))
    state = default_state(doc, cc={"E": 11, "M": 1, "V": 2})
    assert state.cc == {"E": 11, "M": 1, "V": 2}
    assert state.lanes["1"]["V"] == Lane([(0, 50), (480, 70)], "file")  # the file's CC2, not its CC21
    assert state.tracks["1"].freeze["V"] is True


def test_a_track_named_as_another_instrument_starts_off():
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 1, 72, 80)]},
                                {"name": "Flauti", "channel": 1, "notes": [(0, 1, 84, 80)]},
                                {"name": "", "channel": 2, "notes": [(0, 1, 60, 80)]}]))
    state = default_state(doc)
    assert [track.on for track in state.tracks.values()] == [True, False, True]


def test_the_orchestras_strings_are_on_and_its_winds_off():
    from pathlib import Path

    doc = parse_midi((Path(__file__).parent.parent / "samples" / "beethoven-coriolan.mid").read_bytes())
    state = default_state(doc)
    on = [track.name for track in doc.tracks if state.tracks[track.id].on]
    assert on == ["violino1:violinoi", "violino2:violinoii", "viole:shared", "violoncelloStaff:", "contrabassoStaff:"]


# --- solo or section, and what else a render is told --------------------------------------------------

def test_a_file_is_opened_with_a_guess_of_who_is_a_solo_player_and_no_difference_made_of_it():
    from helpers import make_midi
    from string_emotizer.midi_io import parse_midi

    doc = parse_midi(make_midi([{"name": "Solo Violin", "notes": [(0, 4, 72, 80)]},
                                {"name": "Violins", "notes": [(0, 4, 67, 80)]},
                                {"name": "Contrabass", "notes": [(0, 4, 36, 80)]}]))
    state = default_state(doc)
    assert [track.solo for track in state.tracks.values()] == [True, False, False]
    assert state.solo_contrast == 0.0 and state.personal == "off"
    assert [track.library for track in state.tracks.values()] == ["generic"] * 3  # a library is chosen track by track


def test_the_new_settings_go_through_json_and_a_change_of_numbers():
    from helpers import make_midi
    from string_emotizer.midi_io import parse_midi
    from string_emotizer.project import retarget, state_from_json, state_to_json

    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80)]}]))
    state = default_state(doc)
    state.tracks["1"].solo = False
    state.tracks["1"].library = "My Strings"
    state.solo_contrast, state.personal = 0.35, "rule"
    assert state_from_json(state_to_json(state)) == state
    moved = retarget(doc, state, {"E": 7, "M": 1, "V": 21})
    assert (moved.tracks["1"].solo, moved.tracks["1"].library, moved.solo_contrast, moved.personal) == (False, "My Strings", 0.35, "rule")


@pytest.mark.parametrize("spoil", [
    lambda d: d["tracks"]["1"].update(solo="yes"),
    lambda d: d.update(solo_contrast=1.5),
    lambda d: d.update(solo_contrast=float("nan")),
    lambda d: d.update(solo_contrast=True),
    lambda d: d.update(personal="mine"),
    lambda d: d["tracks"]["1"].update(library=""),
    lambda d: d["tracks"]["1"].update(library=7),
])
def test_new_settings_that_are_none_are_refused(spoil):
    from helpers import make_midi
    from string_emotizer.midi_io import parse_midi
    from string_emotizer.project import state_from_json, state_to_json

    data = state_to_json(default_state(parse_midi(make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80)]}]))))
    spoil(data)
    with pytest.raises(ValueError):
        state_from_json(data)


def test_a_state_from_before_the_new_settings_is_still_a_state():
    from helpers import make_midi
    from string_emotizer.midi_io import parse_midi
    from string_emotizer.project import state_from_json, state_to_json

    data = state_to_json(default_state(parse_midi(make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80)]}]))))
    for key in ("solo_contrast", "personal"):
        data.pop(key)
    for key in ("solo", "library"):
        data["tracks"]["1"].pop(key)
    state = state_from_json(data)
    assert (state.tracks["1"].solo, state.tracks["1"].library, state.solo_contrast, state.personal) == (False, "generic", 0.0, "off")


# --- the strength of the vibrato, apart from that of E and M ----------------------------------------

def test_the_vibrato_has_a_strength_of_its_own_that_begins_as_normal():
    from string_emotizer.project import retarget, state_from_json, state_to_json

    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80)]}]))
    state = default_state(doc)
    assert state.intensity == STRENGTHS["normal"] and state.vibrato_intensity == STRENGTHS["normal"]
    state.intensity, state.vibrato_intensity = STRENGTHS["aggressive"], STRENGTHS["subtle"]
    data = state_to_json(state)
    assert data["intensity"] == 0.74 and data["vibrato_intensity"] == 0.21
    assert state_from_json(data) == state
    assert retarget(doc, state, {"E": 11, "M": 1, "V": 2}).vibrato_intensity == STRENGTHS["subtle"]


def test_a_state_that_says_one_strength_means_it_for_the_vibrato_too():
    from string_emotizer.project import state_from_json, state_to_json

    data = state_to_json(default_state(parse_midi(make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80)]}]))))
    data["intensity"] = "mild"
    del data["vibrato_intensity"]  # as a page from before the two were apart sends it
    assert state_from_json(data).vibrato_intensity == STRENGTHS["mild"]
    data["vibrato_intensity"] = "deep"
    with pytest.raises(ValueError, match="deep"):
        state_from_json(data)


def test_attack_and_release_begin_in_the_middle_and_go_through_json_and_a_change_of_numbers():
    from string_emotizer.project import retarget, state_from_json, state_to_json

    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80)]}]))
    state = default_state(doc)
    assert (state.attack, state.release) == (0.5, 0.5)
    state.attack, state.release = 0.85, 0.2
    said = state_to_json(state)
    assert (said["attack"], said["release"]) == (0.85, 0.2)
    assert state_from_json(said) == state
    moved = retarget(doc, state, {"E": 7, "M": 1, "V": 21})
    assert (moved.attack, moved.release) == (0.85, 0.2)


def test_a_state_from_before_attack_and_release_has_both_in_the_middle():
    from string_emotizer.project import state_from_json, state_to_json

    data = state_to_json(default_state(parse_midi(make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80)]}]))))
    del data["attack"], data["release"]
    state = state_from_json(data)
    assert (state.attack, state.release) == (0.5, 0.5)


@pytest.mark.parametrize("name", ["attack", "release"])
@pytest.mark.parametrize("value", [1.5, -0.1, float("nan"), True, "slow", None])
def test_an_attack_or_a_release_that_is_none_is_refused(name, value):
    from string_emotizer.project import state_from_json, state_to_json

    data = state_to_json(default_state(parse_midi(make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80)]}]))))
    data[name] = value
    with pytest.raises(ValueError):
        state_from_json(data)


# --- a strength: a number from 0 to 1, five of which have names ---------------------------------------

def test_the_five_strengths_are_names_of_numbers_with_extreme_at_one():
    from string_emotizer.project import strength, strength_said

    assert STRENGTHS == {"subtle": 0.21, "mild": 0.37, "normal": 0.53, "aggressive": 0.74, "extreme": 1.0}
    assert tuple(STRENGTHS) == INTENSITIES
    assert strength("normal") == 0.53 and strength(0.6) == 0.6 and strength(0) == 0.0 and strength(1) == 1.0
    assert isinstance(strength(1), float)
    assert strength_said(0.53) == "normal" and strength_said("extreme") == "extreme" and strength_said(1) == "extreme"
    assert strength_said(0.6) == "0.6" and strength_said(0.25) == "0.25" and strength_said(0) == "0"


@pytest.mark.parametrize("value", ["loud", "Normal", 1.01, -0.1, float("nan"), True, None, "0.5", [0.5]])
def test_what_is_no_strength_is_refused(value):
    from string_emotizer.project import strength

    with pytest.raises(ValueError):
        strength(value)


def test_a_state_takes_a_strength_as_a_number_or_by_its_name():
    from string_emotizer.project import state_from_json, state_to_json

    data = state_to_json(default_state(parse_midi(make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80)]}]))))
    assert data["intensity"] == 0.53 and data["vibrato_intensity"] == 0.53
    data["intensity"], data["vibrato_intensity"] = 0.6, "subtle"  # (a name: as a page from before the slider says it)
    state = state_from_json(data)
    assert (state.intensity, state.vibrato_intensity) == (0.6, 0.21)
    for spoiled in (1.5, "loud", True, float("nan")):
        with pytest.raises(ValueError):
            state_from_json({**data, "intensity": spoiled})
        with pytest.raises(ValueError):
            state_from_json({**data, "vibrato_intensity": spoiled})


# --- the tempo, when it is not the file's -------------------------------------------------------------

def test_the_tempo_is_the_files_until_it_is_set_and_goes_through_json_and_a_change_of_numbers():
    from string_emotizer.project import retarget, state_from_json, state_to_json, timed

    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80)]}], tempos=[(0, 120), (2, 60)]))
    state = default_state(doc)
    assert state.bpm is None and state_to_json(state)["bpm"] is None
    assert timed(doc, state) is doc
    state.bpm = 96.5
    said = state_to_json(state)
    assert said["bpm"] == 96.5 and state_from_json(said) == state
    assert retarget(doc, state, {"E": 7, "M": 1, "V": 21}).bpm == 96.5
    slower = timed(doc, state)
    assert slower.tempo == doc.tempo.at_bpm(96.5) and slower.tracks == doc.tracks and slower.length == doc.length
    del said["bpm"]  # (a state of a page from before the tempo could be set)
    assert state_from_json(said).bpm is None


@pytest.mark.parametrize("value", [0, 4, 1000, "fast", True, float("nan"), [120]])
def test_a_tempo_that_is_none_is_refused(value):
    from string_emotizer.project import state_from_json, state_to_json

    data = state_to_json(default_state(parse_midi(make_midi([{"name": "Violin", "notes": [(0, 4, 72, 80)]}]))))
    data["bpm"] = value
    with pytest.raises(ValueError):
        state_from_json(data)
