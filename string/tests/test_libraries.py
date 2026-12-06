"""The libraries the owner has added: kept in a folder each, measured, put aside and brought back."""

import numpy as np
import pytest

from helpers import recording_of, write_wav
from string_emotizer import libraries, measure
from string_emotizer.libraries import LibraryError

CC = {"E": 11, "M": 1, "V": 21}


def names(home):
    said = libraries.listing(home)
    return [entry["name"] for entry in said["libraries"]], [entry["name"] for entry in said["kept"]]


def test_a_home_without_libraries_lists_none(tmp_path):
    assert libraries.listing(tmp_path) == {"libraries": [], "kept": []}


def test_a_library_is_added_and_listed(tmp_path):
    libraries.add(tmp_path, "Berlin Strings")
    libraries.add(tmp_path, "현악 A")
    assert names(tmp_path) == (["Berlin Strings", "현악 A"], [])
    assert (tmp_path / "libraries" / "Berlin Strings").is_dir()
    assert libraries.listing(tmp_path)["libraries"][0]["measured"] == {}


@pytest.mark.parametrize("name, kind", [("", "bad_name"), ("  ", "bad_name"), ("a/b", "bad_name"), ("..", "bad_name"),
                                         ("con", "bad_name"), ("x" * 80, "bad_name"), ("a:b", "bad_name"), ("end.", "bad_name"),
                                         ("generic", "reserved"), ("Generic", "reserved"), ("berlin strings", "exists")])
def test_a_name_that_cannot_be_a_library_is_refused(tmp_path, name, kind):
    libraries.add(tmp_path, "Berlin Strings")
    with pytest.raises(LibraryError) as refused:
        libraries.add(tmp_path, name)
    assert refused.value.kind == kind
    assert names(tmp_path) == (["Berlin Strings"], [])


def test_a_library_put_aside_keeps_its_data_and_comes_back(tmp_path):
    libraries.add(tmp_path, "A")
    (tmp_path / "libraries" / "A" / "probe-violin.wav").write_bytes(b"sound")
    libraries.remove(tmp_path, "A", keep_data=True)
    assert names(tmp_path) == ([], ["A"])
    assert libraries.response(tmp_path, "A") is None  # put aside: not used
    with pytest.raises(LibraryError) as refused:  # its name is taken by what was kept: it is brought back, not made anew
        libraries.add(tmp_path, "a")
    assert refused.value.kind == "kept"
    libraries.restore(tmp_path, "A")
    assert names(tmp_path) == (["A"], [])
    assert (tmp_path / "libraries" / "A" / "probe-violin.wav").read_bytes() == b"sound"


def test_a_library_removed_with_its_data_is_gone(tmp_path):
    libraries.add(tmp_path, "A")
    libraries.add(tmp_path, "B")
    libraries.remove(tmp_path, "B", keep_data=True)
    libraries.remove(tmp_path, "A", keep_data=False)
    libraries.remove(tmp_path, "B", keep_data=False)  # one that was put aside can be deleted for good too
    assert names(tmp_path) == ([], [])
    assert list((tmp_path / "libraries").iterdir()) == []
    libraries.add(tmp_path, "A")  # and the name is free again


def test_what_is_not_there_cannot_be_removed_or_brought_back(tmp_path):
    libraries.add(tmp_path, "A")
    for act in (lambda: libraries.remove(tmp_path, "B", keep_data=True), lambda: libraries.restore(tmp_path, "B"),
                lambda: libraries.restore(tmp_path, "A"), lambda: libraries.write_probe(tmp_path, "B", "violin", CC),
                lambda: libraries.remove(tmp_path, "generic", keep_data=False)):
        with pytest.raises(LibraryError) as refused:
            act()
        assert refused.value.kind == "unknown"


def test_only_a_library_folder_is_ever_deleted(tmp_path):
    libraries.add(tmp_path, "A")
    stray = tmp_path / "libraries" / "not a library"
    stray.mkdir()
    (stray / "keep.txt").write_text("mine")
    with pytest.raises(LibraryError):
        libraries.remove(tmp_path, "not a library", keep_data=False)
    assert (stray / "keep.txt").is_file()


def test_the_probe_is_written_into_the_librarys_folder(tmp_path):
    libraries.add(tmp_path, "A")
    path = libraries.write_probe(tmp_path, "A", "cello", {"E": 11, "M": 1, "V": 2})
    assert path == tmp_path / "libraries" / "A" / "probe-cello.mid"
    assert path.read_bytes() == measure.probe_midi("cello", {"E": 11, "M": 1, "V": 2})
    with pytest.raises(LibraryError) as refused:
        libraries.write_probe(tmp_path, "A", "harp", CC)
    assert refused.value.kind == "bad_family"


def recorded(folder, family, name=None, **how):
    steps = measure.plan(family)
    samples = recording_of(steps, 22050, level=lambda e, m: -30 * (1 - e / 127) - 12 * (1 - m / 127),
                           brightness=lambda m: m / 127, vibrato=lambda v: 25 * v / 127, starts_at=0.5, **how)
    write_wav(folder / (name or f"probe-{family}.wav"), samples, 22050, bits=24, channels=2)


def test_recordings_in_the_folder_are_measured_and_the_library_answers_for_them(tmp_path):
    libraries.add(tmp_path, "A")
    folder = tmp_path / "libraries" / "A"
    with pytest.raises(LibraryError) as refused:
        libraries.measure_recordings(tmp_path, "A")
    assert refused.value.kind == "no_recording"
    assert libraries.response(tmp_path, "A") is None  # not measured yet
    recorded(folder, "violin", "Probe-Violin (bounce 2).WAV")
    (folder / "probe-cello.wav").write_bytes(b"RIFF....WAVEnothing")
    said = libraries.measure_recordings(tmp_path, "A")
    assert said["measured"] == ["violin"] and said["problems"] == {"cello": "not_wav"}
    entry = libraries.listing(tmp_path)["libraries"][0]
    violin = entry["measured"]["violin"]
    assert violin["E"]["works"] and violin["E"]["range"] == pytest.approx(30, abs=1.5)
    assert violin["M"]["works"] and violin["M"]["level"] == pytest.approx(12, abs=1)
    assert violin["V"]["works"] and violin["V"]["depth"] == pytest.approx(25, abs=3)
    assert violin["recording"] == "Probe-Violin (bounce 2).WAV"
    response = libraries.response(tmp_path, "A")
    even = response.through("E", "violin", np.array([0.5]))[0] * 127  # the square law at 64 is -11.9 dB: on this fader 76.6
    assert even == pytest.approx(127 * (1 - 11.9 / 30), abs=3)
    # a measurement is kept when the library is put aside and brought back
    libraries.remove(tmp_path, "A", keep_data=True)
    libraries.restore(tmp_path, "A")
    assert libraries.listing(tmp_path)["libraries"][0]["measured"]["violin"] == violin


def test_when_no_recording_can_be_measured_it_is_said_why(tmp_path):
    libraries.add(tmp_path, "A")
    write_wav(tmp_path / "libraries" / "A" / "probe-viola.wav", np.zeros(22050 * 5), 22050)
    with pytest.raises(LibraryError) as refused:
        libraries.measure_recordings(tmp_path, "A")
    assert refused.value.kind == "not_measured" and refused.value.detail == {"viola": "silent"}


def test_generic_and_a_library_nobody_added_answer_nothing(tmp_path):
    assert libraries.response(tmp_path, "generic") is None
    assert libraries.response(tmp_path, "Nobody") is None


@pytest.mark.parametrize("measured", [
    ["violin"],  # not what it is made of
    {"violin": {"recording": "x.wav"}},  # nothing measured in it
    {"violin": {"recording": "x.wav", "points": {"E": {"level": [float("nan")] * 9, "works": True}}, "tables": {}}},
    {"violin": {"recording": "x.wav", "points": {}, "tables": {"E": [1, 2], "M": "x", "V": None}}},
])
def test_a_note_somebody_damaged_does_not_break_the_listing_or_a_render(tmp_path, measured):
    import json

    libraries.add(tmp_path, "A")
    libraries.add(tmp_path, "B")
    (tmp_path / "libraries" / "A" / "library.json").write_text(json.dumps({"name": "A", "removed": False, "measured": measured}))
    said = libraries.listing(tmp_path)
    assert [entry["name"] for entry in said["libraries"]] == ["A", "B"] and said["libraries"][0]["measured"] == {}
    json.dumps(said, allow_nan=False)  # what the page is sent is JSON
    assert libraries.response(tmp_path, "A") is None
