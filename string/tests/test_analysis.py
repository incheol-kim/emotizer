import numpy as np

from helpers import make_midi
from string_emotizer.midi_io import parse_midi
from string_emotizer.project import default_state
from string_emotizer.render.analysis import FRAME_HZ, analyse
from string_emotizer.render.features import ROLES

MELODY = [(i, 1, pitch, 80) for i, pitch in enumerate([72, 74, 76, 77, 79, 77, 76, 74, 72, 74, 76, 79, 81, 79, 77, 76])]
HELD = [(0, 8, 64, 70), (8, 8, 65, 70)]
REPEATED = [(i * 0.5, 0.4, 67, 70) for i in range(32)]  # the same note in eighths: an accompaniment


def context(tracks):
    doc = parse_midi(make_midi(tracks))
    state = default_state(doc)
    return analyse(doc, state, [track.id for track in doc.tracks])


def role_at(ctx, id, seconds):
    return ROLES[ctx.roles[id][int(seconds * FRAME_HZ)]]


def test_a_line_alone_is_the_melody():
    ctx = context([{"name": "Violin", "notes": HELD}])
    assert role_at(ctx, "1", 2.0) == "main_melody"


def test_the_moving_top_voice_is_the_melody_the_lowest_the_bass_the_held_ones_pads():
    ctx = context([
        {"name": "Violin 1", "notes": MELODY},
        {"name": "Violin 2", "notes": HELD},
        {"name": "Viola", "notes": [(0, 8, 60, 70), (8, 8, 62, 70)]},
        {"name": "Cello", "notes": [(0, 8, 48, 70), (8, 8, 43, 70)]},
    ])
    assert [role_at(ctx, id, 4.0) for id in "1234"] == ["main_melody", "pad", "pad", "bass"]


def test_a_melody_in_the_cello_under_repeated_notes_is_found():
    ctx = context([
        {"name": "Violin 1", "notes": REPEATED},
        {"name": "Violin 2", "notes": [(start, length, 64, velocity) for start, length, _, velocity in REPEATED]},
        {"name": "Cello", "notes": [(start, length, pitch - 12, velocity) for start, length, pitch, velocity in MELODY]},
    ])
    assert role_at(ctx, "3", 4.0) == "main_melody"
    assert role_at(ctx, "1", 4.0) == "sub_melody" and role_at(ctx, "2", 4.0) == "sub_melody"


def test_the_melody_can_pass_from_one_voice_to_another():
    rest_then_melody = [(start + 16, length, pitch - 5, velocity) for start, length, pitch, velocity in MELODY]
    ctx = context([
        {"name": "Violin 1", "notes": MELODY + [(16, 8, 76, 70), (24, 8, 77, 70)]},
        {"name": "Viola", "notes": [(0, 8, 60, 70), (8, 8, 62, 70)] + rest_then_melody},
    ])
    assert role_at(ctx, "1", 3.0) == "main_melody" and role_at(ctx, "2", 3.0) != "main_melody"
    assert role_at(ctx, "2", 13.0) == "main_melody" and role_at(ctx, "1", 13.0) != "main_melody"


def test_the_arc_of_the_piece_is_high_where_more_play_higher_and_louder():
    quiet = [(0, 16, 60, 40)]
    full = [(16, 16, pitch, 110) for pitch in (55, 64, 72, 84)]
    ctx = context([
        {"name": "Violin 1", "notes": quiet + [(16, 16, 84, 110)]},
        {"name": "Violin 2", "notes": [(16, 16, 72, 110)]},
        {"name": "Viola", "notes": [(16, 16, 64, 110)]},
        {"name": "Cello", "notes": [(16, 16, 55, 110)]},
    ])
    early, late = ctx.arc[int(4 * FRAME_HZ)], ctx.arc[int(12 * FRAME_HZ)]
    assert late > early + 0.5 and -1 <= ctx.arc.min() and ctx.arc.max() <= 1
    assert len(ctx.arc) == len(ctx.t) == len(ctx.roles["1"])


def test_a_key_switch_is_not_part_of_a_line():
    ctx = context([{"name": "Violin", "notes": [(0, 16, 24, 100)] + MELODY}])
    assert ctx.lines["1"].pitches.min() == 72


def test_dynamics_written_as_volume_events_raise_and_lower_the_arc():
    # one velocity throughout; the score's dynamics are in CC7, as some notation programs write them
    held = [(0, 16, 72, 80), (16, 16, 72, 80)]
    quiet_then_loud = {7: [(0, 40), (16, 110)]}
    ctx = context([{"name": "Violin 1", "notes": held, "cc": quiet_then_loud},
                   {"name": "Cello", "notes": [(0, 16, 48, 80), (16, 16, 48, 80)], "cc": quiet_then_loud}])
    rise = ctx.arc[int(12 * FRAME_HZ)] - ctx.arc[int(4 * FRAME_HZ)]
    same = context([{"name": "Violin 1", "notes": held}, {"name": "Cello", "notes": [(0, 16, 48, 80), (16, 16, 48, 80)]}])
    without = same.arc[int(12 * FRAME_HZ)] - same.arc[int(4 * FRAME_HZ)]
    assert rise > 0.5 and rise > without + 0.4  # the notes alone say little; the written dynamics say it


def test_a_controller_that_is_one_of_e_m_and_v_is_no_hint():
    held = [(0, 16, 72, 80), (16, 16, 72, 80)]
    doc = parse_midi(make_midi([{"name": "Violin 1", "notes": held, "cc": {2: [(0, 40), (16, 110)]}},
                                {"name": "Cello", "notes": [(0, 16, 48, 80), (16, 16, 48, 80)], "cc": {2: [(0, 40), (16, 110)]}}]))
    as_hint = analyse(doc, default_state(doc), ["1", "2"])
    as_vibrato = analyse(doc, default_state(doc, cc={"E": 11, "M": 1, "V": 2}), ["1", "2"])
    late, early = int(12 * FRAME_HZ), int(4 * FRAME_HZ)
    assert as_hint.arc[late] - as_hint.arc[early] > 0.5
    assert (as_hint.arc[late] - as_hint.arc[early]) > (as_vibrato.arc[late] - as_vibrato.arc[early]) + 0.4


def test_key_switches_and_a_note_that_holds_the_place_take_no_part():
    tune = [(8 + i, 1, 50 + [0, 2, 3, 5, 7][i % 5], 80) for i in range(16)]
    doc = parse_midi(make_midi([
        {"name": "Cello", "notes": [(0, 0.5, 36, 80), *tune, (12, 0.1, 84, 80), (16, 0.1, 86, 80)]},  # a low C at 0, then rests; switches above
        {"name": "Violin", "notes": [(8 + i, 1, 72 + i % 4, 80) for i in range(16)]},
    ]))
    ctx = analyse(doc, default_state(doc), ["1", "2"])
    cello = ctx.lines["1"]
    assert len(cello.starts) == 16 and cello.pitches.min() == 50 and cello.pitches.max() == 57
    assert cello.starts.min() == 4.0  # the music begins at beat 8, not at the note that holds the place
    assert len(cello.velocities) == 16
