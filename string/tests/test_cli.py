import re
import pytest

from helpers import make_midi, messages
from string_emotizer import __version__
from string_emotizer.project import INTENSITIES
from string_emotizer.cli import main
from string_emotizer.midi_io import parse_midi

CURVE = [(0, 30), (1, 90), (2, 60)]


def four_tracks(**changes):
    """Violin 1, Violin 2, Viola, Cello with notes of a second and more. `changes` adds to a
    track by its number: four_tracks(t3={"cc": {11: CURVE}})."""
    tracks = [
        {"name": "Violin 1", "notes": [(0, 4, 72, 80), (4, 4, 74, 80)]},
        {"name": "Violin 2", "notes": [(0, 4, 67, 80), (4, 4, 69, 80)]},
        {"name": "Viola", "notes": [(0, 8, 60, 80)]},
        {"name": "Cello", "notes": [(0, 8, 48, 80)], "cc": {11: CURVE, 1: CURVE}},
    ]
    for key, more in changes.items():
        tracks[int(key[1:]) - 1].update(more)
    return make_midi(tracks)


def has(doc, number, controller):
    return controller in doc.tracks[number - 1].cc


@pytest.fixture
def piece(tmp_path):
    path = tmp_path / "piece.mid"
    path.write_bytes(four_tracks(t3={"cc": {11: CURVE}}))
    return path


def test_version_is_said(capsys):
    with pytest.raises(SystemExit) as stop:
        main(["--version"])
    assert stop.value.code == 0
    assert capsys.readouterr().out.strip() == f"string-emotizer {__version__}"


def test_no_command_shows_the_usage_and_fails(capsys):
    assert main([]) == 2
    assert "usage: string-emotizer" in capsys.readouterr().err


def test_list_names_the_tracks(piece, capsys):
    assert main(["list", str(piece)]) == 0
    lines = capsys.readouterr().out.splitlines()
    row = {number: next(line for line in lines if line.lstrip().startswith(f"{number} ")) for number in (1, 3, 4)}
    assert "Violin 1" in row[1] and "1st Violin" in row[1]
    assert "Viola" in row[3] and "curve" in row[3]  # the file's own E
    assert row[4].count("curve") == 2 and "Cello" in row[4]


def test_list_marks_a_guessed_instrument(tmp_path, capsys):
    path = tmp_path / "plain.mid"
    path.write_bytes(make_midi([{"notes": [(0, 4, 40, 80)]}]))
    assert main(["list", str(path)]) == 0
    assert "Cello ?" in capsys.readouterr().out


def test_render_writes_what_was_asked(piece, tmp_path, capsys):
    before = parse_midi(piece.read_bytes())
    assert main(["render", str(piece), "1:EV", "2:EM", "3:V", "aggressive"]) == 0
    out = parse_midi((tmp_path / "piece_emo.mid").read_bytes())
    assert has(out, 1, 11) and has(out, 1, 21) and not has(out, 1, 1)
    assert has(out, 2, 11) and has(out, 2, 1) and not has(out, 2, 21)
    assert has(out, 3, 21) and out.tracks[2].cc[11] == before.tracks[2].cc[11]  # the file's own E stays
    assert out.tracks[3] == before.tracks[3]  # track 4 was not named: as it came
    assert [track.notes for track in out.tracks] == [track.notes for track in before.tracks]
    assert "piece_emo.mid" in capsys.readouterr().out


def test_a_named_attribute_is_drawn_anew_over_the_files_own(piece, tmp_path):
    before = parse_midi(piece.read_bytes())
    assert main(["render", str(piece), "3:E"]) == 0
    out = parse_midi((tmp_path / "piece_emo.mid").read_bytes())
    assert out.tracks[2].cc[11] != before.tracks[2].cc[11]


def test_the_strength_is_normal_unless_said(piece, tmp_path):
    assert main(["render", str(piece), "1:E"]) == 0
    plain = (tmp_path / "piece_emo.mid").read_bytes()
    assert main(["render", str(piece), "1:E", "normal"]) == 0
    assert (tmp_path / "piece_emo.mid").read_bytes() == plain
    assert main(["render", str(piece), "1:E", "extreme"]) == 0
    assert (tmp_path / "piece_emo.mid").read_bytes() != plain


def test_all_writes_five_files(piece, tmp_path):
    assert main(["render", str(piece), "1:E", "all"]) == 0
    names = sorted(path.name for path in tmp_path.glob("piece_emo_*.mid"))
    assert names == ["piece_emo_aggressive.mid", "piece_emo_extreme.mid", "piece_emo_mild.mid",
                     "piece_emo_normal.mid", "piece_emo_subtle.mid"]
    assert len({(tmp_path / name).read_bytes() for name in names}) == 5


def test_o_names_the_output(piece, tmp_path):
    target = tmp_path / "take two.mid"
    assert main(["render", str(piece), "1:E", "-o", str(target)]) == 0
    assert target.exists() and not (tmp_path / "piece_emo.mid").exists()


def test_the_source_is_not_written_over(piece, capsys):
    before = piece.read_bytes()
    assert main(["render", str(piece), "1:E", "-o", str(piece)]) == 2
    assert piece.read_bytes() == before
    assert "source" in capsys.readouterr().err


def test_freeze_keeps_the_files_curve_and_divides_as_with_both(tmp_path):
    path = tmp_path / "piece.mid"
    path.write_bytes(four_tracks(t2={"cc": {1: CURVE}}))
    before = parse_midi(path.read_bytes())

    assert main(["render", str(path), "2:E", "--freeze", "2:M", "-o", str(tmp_path / "frozen.mid")]) == 0
    assert main(["render", str(path), "2:EM", "-o", str(tmp_path / "both.mid")]) == 0
    assert main(["render", str(path), "2:E", "-o", str(tmp_path / "alone.mid")]) == 0
    frozen, both, alone = (parse_midi((tmp_path / name).read_bytes()).tracks[1] for name in ("frozen.mid", "both.mid", "alone.mid"))

    assert frozen.cc[1] == before.tracks[1].cc[1]  # M was computed with, and not written
    assert frozen.cc[11] == both.cc[11]  # so E is E's part of the two
    assert frozen.cc[11] != alone.cc[11]


def test_cc_option_sets_the_numbers(piece, tmp_path):
    assert main(["render", str(piece), "1:EV", "--cc", "V=2,E=7"]) == 0
    out = parse_midi((tmp_path / "piece_emo.mid").read_bytes())
    assert has(out, 1, 2) and has(out, 1, 7) and not has(out, 1, 21) and not has(out, 1, 11)


def test_inst_option_sets_the_instrument(piece, capsys):
    assert main(["render", str(piece), "1:E", "--inst", "1=cb"]) == 0
    assert "Contrabass" in capsys.readouterr().out


def test_a_track_not_named_keeps_everything(piece, tmp_path):
    assert main(["render", str(piece), "1:EMV"]) == 0
    before, after = messages(piece.read_bytes()), messages((tmp_path / "piece_emo.mid").read_bytes())
    assert [m for m in after if m[0] != 1] == [m for m in before if m[0] != 1]  # every chunk but track 1's


@pytest.mark.parametrize("words, said", [
    (["9:E"], "9"),                              # no such track
    (["1:X"], "1:X"),                            # no such attribute
    (["1:E", "loud"], "loud"),                   # no such strength
    (["1:E", "mild", "extreme"], "extreme"),     # two strengths
    (["1:E", "1:V"], "twice"),
    (["aggressive"], "track"),                   # no track named
    (["1:E", "--freeze", "2:M"], "2"),           # freezing a track that is not rendered
    (["1:E", "--cc", "E=1"], "controller"),      # E on M's number
    (["1:E", "--cc", "E=200"], "200"),
    (["1:E", "--inst", "1=harp"], "harp"),
    (["1:E", "all", "-o", "x.mid"], "all"),
])
def test_what_cannot_be_done_is_said_and_nothing_is_written(piece, tmp_path, capsys, words, said):
    assert main(["render", str(piece), *words]) == 2
    assert said in capsys.readouterr().err
    assert sorted(path.name for path in tmp_path.iterdir()) == ["piece.mid"]


def test_a_file_that_is_missing_or_no_midi_is_said(tmp_path, capsys):
    assert main(["list", str(tmp_path / "nothing.mid")]) == 2
    assert "nothing.mid" in capsys.readouterr().err
    (tmp_path / "text.mid").write_text("hello")
    assert main(["render", str(tmp_path / "text.mid"), "1:E"]) == 2
    assert "MIDI" in capsys.readouterr().err


def test_a_korean_file_name(tmp_path, capsys):
    path = tmp_path / "현악 사중주.mid"
    path.write_bytes(four_tracks())
    assert main(["render", str(path), "1:E"]) == 0
    assert (tmp_path / "현악 사중주_emo.mid").exists()
    assert "현악 사중주_emo.mid" in capsys.readouterr().out


# --- what the review of stage 1 found -------------------------------------------------------------

def test_an_output_that_cannot_be_written_is_said_not_thrown(piece, tmp_path, capsys):
    folder = tmp_path / "taken.mid"  # a folder where the file should go
    folder.mkdir()
    assert main(["render", str(piece), "1:E", "-o", str(folder)]) == 2
    assert "cannot be written" in capsys.readouterr().err


def test_a_single_starting_value_of_an_attribute_not_named_is_kept(tmp_path):
    path = tmp_path / "piece.mid"
    path.write_bytes(four_tracks(t1={"cc": {11: [(0, 90)], 1: [(0, 64)]}}))
    assert main(["render", str(path), "1:V"]) == 0
    out = parse_midi((tmp_path / "piece_emo.mid").read_bytes())
    assert out.tracks[0].cc[11] == ((0, 90),) and out.tracks[0].cc[1] == ((0, 64),) and has(out, 1, 21)


def test_a_render_does_not_make_the_file_longer(piece, tmp_path):
    assert main(["render", str(piece), "1:EMV", "2:EMV", "3:EMV", "4:EMV"]) == 0
    assert parse_midi((tmp_path / "piece_emo.mid").read_bytes()).length == parse_midi(piece.read_bytes()).length


def test_freeze_takes_several_tracks_and_does_not_swallow_what_follows(tmp_path):
    path = tmp_path / "piece.mid"
    path.write_bytes(four_tracks(t1={"cc": {1: CURVE}}, t2={"cc": {1: CURVE}}))
    before = parse_midi(path.read_bytes())
    assert main(["render", str(path), "--freeze", "1:M,2:M", "1:E", "2:E", "aggressive"]) == 0
    out = parse_midi((tmp_path / "piece_emo.mid").read_bytes())
    assert out.tracks[0].cc[1] == before.tracks[0].cc[1] and out.tracks[1].cc[1] == before.tracks[1].cc[1]
    assert has(out, 1, 11) and has(out, 2, 11)


def test_o_without_an_extension_gets_one(piece, tmp_path):
    assert main(["render", str(piece), "1:E", "-o", str(tmp_path / "take")]) == 0
    assert (tmp_path / "take.mid").exists() and not (tmp_path / "take").exists()


@pytest.mark.parametrize("words, said", [
    (["1:E", "--cc", "E=²"], "²"),                  # a digit that is no number
    (["1:E", "--inst", "²=vn1"], "²"),
    (["1:E", "--cc", "E=123"], "123"),              # 120 to 127 are channel mode messages (123: all notes off)
])
def test_more_that_cannot_be_done(piece, tmp_path, capsys, words, said):
    assert main(["render", str(piece), *words]) == 2
    assert said in capsys.readouterr().err
    assert sorted(path.name for path in tmp_path.iterdir()) == ["piece.mid"]


# --- the page's server from the command line ------------------------------------------------------

def test_serve_refuses_a_file_that_is_no_midi(tmp_path, capsys):
    (tmp_path / "text.mid").write_text("hello")
    assert main(["serve", str(tmp_path / "text.mid"), "--no-open"]) == 2
    assert "MIDI" in capsys.readouterr().err


def test_serve_says_when_its_port_is_taken(capsys):
    import socket

    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        assert main(["serve", "--no-open", "--port", str(taken.getsockname()[1])]) == 2
    assert "port" in capsys.readouterr().err


# --- one player or a section, a library for a track, a style of one's own ----------------------------

@pytest.fixture
def concerto(tmp_path, monkeypatch):
    monkeypatch.setenv("STRING_EMOTIZER_HOME", str(tmp_path / "home"))
    path = tmp_path / "concerto.mid"
    path.write_bytes(make_midi([
        {"name": "Violin", "notes": [(i * 2, 2, 76 + i % 5, 90) for i in range(8)]},
        {"name": "Violins 1", "notes": [(i, 1, 72 + i % 4, 70) for i in range(16)]},
        {"name": "Celli", "notes": [(i * 4, 4, 48, 70) for i in range(4)]},
        {"name": "Contrabasses", "notes": [(i * 4, 4, 36, 70) for i in range(4)]},
    ]))
    return path


def curve(path, number, controller):
    return parse_midi(path.read_bytes()).tracks[number - 1].cc.get(controller, ())


def test_list_says_who_is_taken_for_one_player(concerto, capsys):
    assert main(["list", str(concerto)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "section" in lines[2] and "section" in lines[3]  # beside a contrabass a plain "Violin" is a section too
    assert "--solo" in lines[-1]


def test_a_difference_between_a_player_and_the_sections_is_asked_for(concerto, tmp_path):
    words = [str(concerto), "1:EM", "2:EM", "3:EM", "4:EM"]
    assert main(["render", *words, "-o", str(tmp_path / "plain.mid")]) == 0
    assert main(["render", *words, "--contrast", "1", "-o", str(tmp_path / "sections.mid")]) == 0
    assert main(["render", *words, "--contrast", "1", "--solo", "1", "-o", str(tmp_path / "solo.mid")]) == 0
    assert messages((tmp_path / "plain.mid").read_bytes()) == messages((tmp_path / "sections.mid").read_bytes())  # all sections: as ever
    assert curve(tmp_path / "solo.mid", 1, 1) != curve(tmp_path / "plain.mid", 1, 1)
    solo, plain = (sum(v for _, v in curve(tmp_path / f"{name}.mid", 1, 1)) / len(curve(tmp_path / f"{name}.mid", 1, 1))
                   for name in ("solo", "plain"))
    assert solo > plain + 3  # the player stands above where it stood


@pytest.mark.parametrize("words, said", [
    (["--contrast", "1.5"], "between 0 and 1"),
    (["--solo", "9"], "no track 9"),
    (["--solo", "x"], "--solo takes track numbers"),
    (["--solo", "1", "--section", "1"], "both"),
    (["--library", "Nobody"], "Nobody"),
    (["--library", "9=A"], "no track 9"),
    (["--personal", "rule"], "nothing was learned"),
])
def test_what_cannot_be_done_with_them_is_refused(concerto, capsys, words, said):
    assert main(["render", str(concerto), "1:EM", *words]) == 2
    assert said in capsys.readouterr().err
    assert not concerto.with_name("concerto_emo.mid").exists()


def test_a_track_is_rendered_for_its_library_and_by_the_owners_style(concerto, tmp_path):
    import json
    from string_emotizer import libraries

    home = tmp_path / "home"
    libraries.add(home, "Upper")
    half_up = [min(127, 64 + value // 2) for value in range(128)]
    note = home / "libraries" / "Upper" / "library.json"
    points = {"E": {"level": [-30.0, 0.0], "works": True}, "M": {"level": [-12.0, 0.0], "brightness": [-1.0, 0.0], "works": True},
              "V": {"depth": [0.0, 25.0], "tremor": [0.0, 0.1], "by": "pitch", "works": True}}
    note.write_text(json.dumps({"name": "Upper", "removed": False, "measured": {
        "violin": {"recording": "x.wav", "points": points, "tables": {"E": list(range(128)), "M": half_up, "V": half_up}}}}))
    words = [str(concerto), "1:M", "2:M"]
    assert main(["render", *words, "-o", str(tmp_path / "plain.mid")]) == 0
    assert main(["render", *words, "--library", "Upper", "-o", str(tmp_path / "all.mid")]) == 0
    assert main(["render", *words, "--library", "2=Upper", "-o", str(tmp_path / "second.mid")]) == 0
    assert min(v for _, v in curve(tmp_path / "all.mid", 1, 1)) >= 64 and min(v for _, v in curve(tmp_path / "all.mid", 2, 1)) >= 64
    assert curve(tmp_path / "second.mid", 1, 1) == curve(tmp_path / "plain.mid", 1, 1)
    assert min(v for _, v in curve(tmp_path / "second.mid", 2, 1)) >= 64

    (home / "personal").mkdir()
    (home / "personal" / "style.json").write_text(json.dumps({"style": {
        "level": [0.8, 0.8, 0.8, 0.8], "range": [0.1, 0.1, 0.1, 0.1], "liveliness": [0.34, 0.22], "e_reference": 0.8,
        "flow_seconds": 1.0, "vibrato_depth": 1.0, "vibrato_delay": 1.0}}))
    assert main(["render", *words, "--personal", "rule", "-o", str(tmp_path / "own.mid")]) == 0
    own, plain = ([v for _, v in curve(tmp_path / f"{name}.mid", 1, 1)] for name in ("own", "plain"))
    assert sum(own) / len(own) > sum(plain) / len(plain) + 10
    assert main(["render", *words, "--personal", "neural", "-o", str(tmp_path / "model.mid")]) == 2  # no model of one's own yet
    assert not (tmp_path / "model.mid").exists()


def test_list_counts_the_notes_that_are_music_and_says_how_many_are_not(tmp_path, capsys):
    tune = [(8 + i, 1, 67 + i % 5, 80) for i in range(8)]
    path = tmp_path / "switched.mid"
    path.write_bytes(make_midi([{"name": "Violin", "notes": [(0, 0.1, 24, 80), *tune, (10, 0.1, 26, 80)]},
                                {"name": "Viola", "notes": [(i, 1, 60, 80) for i in range(8)]}]))
    assert main(["list", str(path)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert " 8 +2 " in lines[2] and " 8 " in lines[3] and "+" not in lines[3]
    assert "no music" in lines[-1]


def test_generic_is_a_library_however_it_is_written(concerto, tmp_path):
    assert main(["render", str(concerto), "1:M", "--library", "GENERIC", "-o", str(tmp_path / "a.mid")]) == 0
    assert main(["render", str(concerto), "1:M", "--library", "1=Generic", "-o", str(tmp_path / "b.mid")]) == 0


# --- what is written after run.bat without a command is for the page ---------------------------------

@pytest.mark.parametrize("words, meant", [
    (["piece.mid"], ["serve", "piece.mid"]),
    (["5860"], ["serve", "--port", "5860"]),
    (["piece.mid", "5860"], ["serve", "piece.mid", "--port", "5860"]),
    (["5860", "piece.mid", "--no-open"], ["serve", "--port", "5860", "piece.mid", "--no-open"]),
    (["--no-open"], ["serve", "--no-open"]),
    (["--port", "5860"], ["serve", "--port", "5860"]),
    (["serve", "5860"], ["serve", "--port", "5860"]),
    (["serve", "piece.mid", "--port", "5860"], ["serve", "piece.mid", "--port", "5860"]),
    ([], []),
    (["--version"], ["--version"]),
    (["-h"], ["-h"]),
    (["list", "piece.mid"], ["list", "piece.mid"]),
    (["render", "piece.mid", "1:E", "--contrast", "1"], ["render", "piece.mid", "1:E", "--contrast", "1"]),
])
def test_a_file_or_a_port_without_a_command_starts_the_page(words, meant):
    from string_emotizer.cli import shorthand

    assert shorthand(words) == meant


def test_the_page_is_started_on_the_port_and_with_the_file_that_are_written_bare(tmp_path, capsys):
    import socket

    assert main([str(tmp_path / "missing.mid")]) == 2  # taken for the page's file, and said to be unreadable
    assert "cannot be read" in capsys.readouterr().err
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = str(taken.getsockname()[1])
        assert main([port, "--no-open"]) == 2  # taken for the page's port
        assert f"port {port} cannot be used" in capsys.readouterr().err


def test_a_port_that_is_none_is_refused(capsys):
    assert main(["serve", "--no-open", "--port", "70000"]) == 2
    assert "between 1 and 65535" in capsys.readouterr().err


# --- everything the page can set, from the command line ---------------------------------------------

def test_emphasis_is_the_pages_solo_emphasis_and_contrast_its_older_name(concerto, tmp_path, capsys):
    words = [str(concerto), "1:EM", "2:EM", "3:EM", "4:EM", "--solo", "1"]
    assert main(["render", *words, "--emphasis", "1", "-o", str(tmp_path / "emphasis.mid")]) == 0
    assert main(["render", *words, "--contrast", "1", "-o", str(tmp_path / "contrast.mid")]) == 0
    assert main(["render", *words, "-o", str(tmp_path / "plain.mid")]) == 0
    assert (tmp_path / "emphasis.mid").read_bytes() == (tmp_path / "contrast.mid").read_bytes()
    assert (tmp_path / "emphasis.mid").read_bytes() != (tmp_path / "plain.mid").read_bytes()
    capsys.readouterr()
    assert main(["render", str(concerto), "1:EM", "--emphasis", "1.5"]) == 2
    assert "--emphasis" in capsys.readouterr().err


def test_all_names_every_string_track(tmp_path):
    path = tmp_path / "piece.mid"
    path.write_bytes(make_midi([
        {"name": "Violin 1", "notes": [(0, 4, 72, 80), (4, 4, 74, 80)]},
        {"name": "Flute", "notes": [(0, 4, 84, 80), (4, 4, 86, 80)]},
        {"name": "Viola", "notes": [(0, 8, 60, 80)]},
        {"name": "Cello", "notes": [(0, 8, 48, 80)]},
    ]))
    assert main(["render", str(path), "all:EV", "-o", str(tmp_path / "all.mid")]) == 0
    assert main(["render", str(path), "1:EV", "3:EV", "4:EV", "-o", str(tmp_path / "each.mid")]) == 0
    assert (tmp_path / "all.mid").read_bytes() == (tmp_path / "each.mid").read_bytes()
    out = parse_midi((tmp_path / "all.mid").read_bytes())
    assert has(out, 1, 11) and has(out, 1, 21) and not has(out, 1, 1)
    assert not out.tracks[1].cc  # the flute is no string: all does not name it


def test_a_track_named_beside_all_is_as_it_is_named(piece, tmp_path):
    assert main(["render", str(piece), "all:EMV", "2:V", "-o", str(tmp_path / "out.mid")]) == 0
    out = parse_midi((tmp_path / "out.mid").read_bytes())
    assert has(out, 1, 11) and has(out, 1, 1) and has(out, 1, 21)
    assert has(out, 2, 21) and not has(out, 2, 11) and not has(out, 2, 1)


def test_all_in_freeze_solo_and_section(concerto, tmp_path, capsys):
    words = [str(concerto), "all:EM", "--emphasis", "1"]
    assert main(["render", *words, "--solo", "all", "-o", str(tmp_path / "solos.mid")]) == 0
    assert main(["render", *words, "--solo", "1,2,3,4", "-o", str(tmp_path / "each.mid")]) == 0
    assert (tmp_path / "solos.mid").read_bytes() == (tmp_path / "each.mid").read_bytes()
    # a track named by its number is what its number says, whatever all says
    assert main(["render", *words, "--section", "all", "--solo", "1", "-o", str(tmp_path / "one.mid")]) == 0
    assert main(["render", *words, "--section", "2,3,4", "--solo", "1", "-o", str(tmp_path / "one-each.mid")]) == 0
    assert (tmp_path / "one.mid").read_bytes() == (tmp_path / "one-each.mid").read_bytes()
    assert main(["render", str(concerto), "all:E", "--freeze", "all:M", "-o", str(tmp_path / "frozen.mid")]) == 0
    assert main(["render", str(concerto), "1:E", "2:E", "3:E", "4:E", "--freeze", "1:M,2:M,3:M,4:M", "-o", str(tmp_path / "frozen-each.mid")]) == 0
    assert (tmp_path / "frozen.mid").read_bytes() == (tmp_path / "frozen-each.mid").read_bytes()


def test_all_without_a_string_track_is_refused(tmp_path, capsys):
    path = tmp_path / "winds.mid"
    path.write_bytes(make_midi([{"name": "Flute", "notes": [(0, 4, 84, 80)]}, {"name": "Oboe", "notes": [(0, 4, 72, 80)]}]))
    assert main(["render", str(path), "all:E"]) == 2
    assert "no track" in capsys.readouterr().err


def test_a_render_says_what_it_was_made_with(concerto, capsys):
    assert main(["render", str(concerto), "1:EMV", "3:EM", "aggressive", "--emphasis", "0.5", "--solo", "1", "--inst", "3=vc"]) == 0
    said = capsys.readouterr().out.splitlines()
    assert "aggressive" in said[0] and "solo emphasis 0.5" in said[0]
    first, third = said[1], said[2]
    assert "1st Violin" in first and "solo" in first and "generic" in first
    assert "Cello" in third and "section" in third


def test_list_says_how_a_guess_is_put_right(concerto, capsys):
    assert main(["list", str(concerto)]) == 0
    last = capsys.readouterr().out.splitlines()[-1]
    assert "--inst" in last and "vn1, vn2, va, vc, cb" in last and "--emphasis" in last


def test_list_says_which_tracks_are_taken_for_strings(tmp_path, capsys):
    path = tmp_path / "piece.mid"
    path.write_bytes(make_midi([{"name": "Violin 1", "notes": [(0, 4, 72, 80)]}, {"name": "Flute", "notes": [(0, 4, 84, 80)]}]))
    assert main(["list", str(path)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[1].split()[-1] == "string?"
    assert lines[2].split()[-1] == "yes" and lines[3].split()[-1] == "no"  # all:EMV names the first, not the second
    assert "all" in lines[-1]


# --- the strength of the vibrato, apart from that of E and M ----------------------------------------

def test_a_strength_written_bare_is_that_of_e_m_and_v_together(piece, tmp_path, capsys):
    words = [str(piece), "1:EMV"]
    assert main(["render", *words, "-o", str(tmp_path / "usual.mid")]) == 0
    capsys.readouterr()
    assert main(["render", *words, "aggressive", "-o", str(tmp_path / "strong.mid")]) == 0
    said = capsys.readouterr().out.splitlines()[0]
    assert "E and M aggressive" in said and "V aggressive" in said
    usual, strong = (parse_midi((tmp_path / f"{name}.mid").read_bytes()).tracks[0].cc for name in ("usual", "strong"))
    assert strong[11] != usual[11] and strong[21] != usual[21]
    assert max(v for _, v in strong[21]) > max(v for _, v in usual[21])
    # ... and the same as saying it of each
    assert main(["render", *words, "--em", "aggressive", "--v", "aggressive", "-o", str(tmp_path / "each.mid")]) == 0
    assert (tmp_path / "each.mid").read_bytes() == (tmp_path / "strong.mid").read_bytes()


def test_em_and_v_set_the_two_strengths_apart(piece, tmp_path, capsys):
    words = [str(piece), "1:EMV"]
    for name, more in (("usual", []), ("shallow", ["--v", "subtle"]), ("strong", ["--em", "aggressive"]),
                       ("both", ["--em", "aggressive", "--v", "subtle"])):
        assert main(["render", *words, *more, "-o", str(tmp_path / f"{name}.mid")]) == 0
    said = capsys.readouterr().out.splitlines()
    assert "E and M aggressive" in said[-2] and "V subtle" in said[-2]
    usual, shallow, strong, both = (parse_midi((tmp_path / f"{name}.mid").read_bytes()).tracks[0].cc
                                    for name in ("usual", "shallow", "strong", "both"))
    assert shallow[11] == usual[11] and shallow[1] == usual[1] and shallow[21] != usual[21]  # --v: the vibrato alone
    assert max(v for _, v in shallow[21]) < max(v for _, v in usual[21])
    assert strong[21] == usual[21] and strong[11] != usual[11]  # --em: E and M alone, the vibrato as usual
    assert both[11] == strong[11] and both[21] == shallow[21]


def test_all_written_bare_is_five_files_with_e_m_and_v_alike(piece, tmp_path):
    assert main(["render", str(piece), "1:EMV", "all"]) == 0
    names = sorted(path.name for path in tmp_path.glob("piece_emo_*.mid"))
    assert names == ["piece_emo_aggressive.mid", "piece_emo_extreme.mid", "piece_emo_mild.mid",
                     "piece_emo_normal.mid", "piece_emo_subtle.mid"]
    assert main(["render", str(piece), "1:EMV", "--em", "mild", "--v", "mild", "-o", str(tmp_path / "one.mid")]) == 0
    assert (tmp_path / "one.mid").read_bytes() == (tmp_path / "piece_emo_mild.mid").read_bytes()


def test_all_of_both_strengths_is_twenty_five_files(piece, tmp_path):
    assert main(["render", str(piece), "1:EMV", "--em", "all", "--v", "all"]) == 0
    names = sorted(path.name for path in tmp_path.glob("piece_emo_*.mid"))
    assert len(names) == 25 and "piece_emo_em-subtle_v-extreme.mid" in names and "piece_emo_em-normal_v-normal.mid" in names
    assert len({(tmp_path / name).read_bytes() for name in names}) == 25
    # each is what the two strengths give when they are asked for alone
    assert main(["render", str(piece), "1:EMV", "--em", "mild", "--v", "aggressive", "-o", str(tmp_path / "one.mid")]) == 0
    assert (tmp_path / "one.mid").read_bytes() == (tmp_path / "piece_emo_em-mild_v-aggressive.mid").read_bytes()


def test_all_of_one_strength_alone_is_five_files_with_the_other_as_it_is_said(piece, tmp_path):
    assert main(["render", str(piece), "1:EMV", "--v", "all"]) == 0
    assert sorted(path.name for path in tmp_path.glob("piece_emo_*.mid")) == [
        "piece_emo_v-aggressive.mid", "piece_emo_v-extreme.mid", "piece_emo_v-mild.mid", "piece_emo_v-normal.mid", "piece_emo_v-subtle.mid"]
    assert main(["render", str(piece), "1:EMV", "--em", "all", "--v", "subtle"]) == 0
    with_em = sorted(path.name for path in tmp_path.glob("piece_emo_em-*.mid"))
    assert with_em == ["piece_emo_em-aggressive.mid", "piece_emo_em-extreme.mid", "piece_emo_em-mild.mid",
                       "piece_emo_em-normal.mid", "piece_emo_em-subtle.mid"]
    assert main(["render", str(piece), "1:EMV", "--em", "mild", "--v", "subtle", "-o", str(tmp_path / "one.mid")]) == 0
    assert (tmp_path / "one.mid").read_bytes() == (tmp_path / "piece_emo_em-mild.mid").read_bytes()


@pytest.mark.parametrize("words, said", [
    (["aggressive", "--em", "mild"], "together"),   # a strength written bare is that of all three: not beside one of its own
    (["aggressive", "--v", "subtle"], "together"),
    (["all", "--v", "all"], "together"),
    (["--v", "loud"], "loud"),
    (["--em", "loud"], "loud"),
    (["--v", "all", "-o", "x.mid"], "-o cannot name them"),
])
def test_what_cannot_be_done_with_the_two_strengths(piece, tmp_path, capsys, words, said):
    assert main(["render", str(piece), "1:EMV", *words]) == 2
    assert said in capsys.readouterr().err
    assert not list(tmp_path.glob("piece_emo*.mid"))


def test_attack_and_release_are_the_pages_two_sliders(concerto, tmp_path, capsys):
    words = [str(concerto), "all:EM"]
    assert main(["render", *words, "-o", str(tmp_path / "plain.mid")]) == 0
    assert "attack 0.5, release 0.5" in capsys.readouterr().out.splitlines()[0]
    assert main(["render", *words, "--attack", "0.5", "--release", "0.5", "-o", str(tmp_path / "middle.mid")]) == 0
    assert (tmp_path / "middle.mid").read_bytes() == (tmp_path / "plain.mid").read_bytes()
    capsys.readouterr()
    assert main(["render", *words, "--attack", "0.9", "--release", "0.2", "-o", str(tmp_path / "slow.mid")]) == 0
    assert "attack 0.9, release 0.2" in capsys.readouterr().out.splitlines()[0]
    assert (tmp_path / "slow.mid").read_bytes() != (tmp_path / "plain.mid").read_bytes()


@pytest.mark.parametrize("option", ["--attack", "--release"])
@pytest.mark.parametrize("value", ["1.5", "-0.2", "nan"])
def test_an_attack_or_a_release_outside_fast_and_slow_is_refused(concerto, capsys, option, value):
    assert main(["render", str(concerto), "1:EM", f"{option}={value}"]) == 2
    assert option in capsys.readouterr().err


def test_the_help_names_attack_and_release(capsys):
    with pytest.raises(SystemExit):
        main(["render", "--help"])
    said = capsys.readouterr().out
    assert "--attack" in said and "--release" in said and "slow" in said


# --- a strength as a number ----------------------------------------------------------------------------

def test_a_strength_can_be_a_number_and_a_name_is_the_number_it_stands_at(concerto, tmp_path, capsys):
    words = [str(concerto), "all:EMV"]
    assert main(["render", *words, "aggressive", "-o", str(tmp_path / "name.mid")]) == 0
    assert "E and M aggressive, V aggressive" in capsys.readouterr().out.splitlines()[0]
    assert main(["render", *words, "0.74", "-o", str(tmp_path / "number.mid")]) == 0
    assert "E and M aggressive, V aggressive" in capsys.readouterr().out.splitlines()[0]  # (said by its name)
    assert (tmp_path / "number.mid").read_bytes() == (tmp_path / "name.mid").read_bytes()
    assert main(["render", *words, "0.63", "-o", str(tmp_path / "between.mid")]) == 0
    assert "E and M 0.63, V 0.63" in capsys.readouterr().out.splitlines()[0]
    assert (tmp_path / "between.mid").read_bytes() != (tmp_path / "name.mid").read_bytes()


def test_the_two_strengths_take_numbers_apart(concerto, tmp_path, capsys):
    words = [str(concerto), "all:EMV"]
    assert main(["render", *words, "--em", "0.9", "--v", "0.1", "-o", str(tmp_path / "apart.mid")]) == 0
    assert "E and M 0.9, V 0.1" in capsys.readouterr().out.splitlines()[0]
    assert main(["render", *words, "--em", "0.9", "-o", str(tmp_path / "one.mid")]) == 0
    assert "E and M 0.9, V normal" in capsys.readouterr().out.splitlines()[0]
    assert main(["render", *words, "--em", "extreme", "--v", ".3", "-o", str(tmp_path / "mixed.mid")]) == 0
    assert "E and M extreme, V 0.3" in capsys.readouterr().out.splitlines()[0]


def test_all_with_a_number_for_the_other_writes_the_five_files(concerto, tmp_path, capsys):
    import shutil
    piece = tmp_path / "piece.mid"
    shutil.copy(concerto, piece)
    assert main(["render", str(piece), "all:EMV", "--em", "all", "--v", "0.3"]) == 0
    said = capsys.readouterr().out
    assert sorted(path.name for path in tmp_path.glob("piece_emo*.mid")) == sorted(f"piece_emo_em-{name}.mid" for name in INTENSITIES)
    assert said.count("V 0.3") == 5


@pytest.mark.parametrize("words", [["1.5"], ["--em", "1.5"], ["--v", "-0.2"], ["--em", "2"], ["--v", "loud"]])
def test_a_number_that_is_no_strength_is_refused(concerto, capsys, words):
    assert main(["render", str(concerto), "1:EM", *words]) == 2
    assert "0 to 1" in capsys.readouterr().err


def test_a_number_written_bare_does_not_stand_beside_the_two_options_either(concerto, capsys):
    assert main(["render", str(concerto), "1:EMV", "0.6", "--v", "0.2"]) == 2
    assert "together" in capsys.readouterr().err
    assert main(["render", str(concerto), "1:EMV", "0.6", "aggressive"]) == 2
    assert "two strengths" in capsys.readouterr().err


def test_the_help_says_that_a_strength_can_be_a_number(capsys):
    with pytest.raises(SystemExit):
        main(["render", "--help"])
    assert "number from 0 to 1" in " ".join(capsys.readouterr().out.split())


# --- another tempo than the file's ------------------------------------------------------------------

def test_bpm_sets_the_tempo_the_render_computes_with_and_the_file_is_written_at(concerto, tmp_path, capsys):
    words = [str(concerto), "all:EMV"]
    assert main(["render", *words, "-o", str(tmp_path / "plain.mid")]) == 0
    first = capsys.readouterr().out.splitlines()[0]
    assert " bpm;" not in first  # (the file's own tempo is not said)
    before = parse_midi((tmp_path / "plain.mid").read_bytes())
    slower = round(before.tempo.bpm / 2, 2)
    assert main(["render", *words, "--bpm", str(slower), "-o", str(tmp_path / "slower.mid")]) == 0
    assert f"{slower:g} bpm" in capsys.readouterr().out.splitlines()[0]
    after = parse_midi((tmp_path / "slower.mid").read_bytes())
    assert after.tempo == before.tempo.at_bpm(slower) and after.tempo != before.tempo
    assert [track.notes for track in after.tracks] == [track.notes for track in before.tracks]
    assert [track.cc for track in after.tracks] != [track.cc for track in before.tracks]  # (drawn for the slower notes)


@pytest.mark.parametrize("value", ["0", "4", "1000", "nan"])
def test_a_bpm_that_is_no_tempo_is_refused(concerto, capsys, value):
    assert main(["render", str(concerto), "1:EM", "--bpm", value]) == 2
    assert "--bpm" in capsys.readouterr().err


def test_list_says_the_tempo_the_file_has(concerto, capsys):
    assert main(["list", str(concerto)]) == 0
    first = capsys.readouterr().out.splitlines()[0]
    assert re.search(r"\d+(\.\d+)? bpm", first)
