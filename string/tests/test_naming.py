import pytest

from string_emotizer.naming import BadSaveName, SaveName, bump, default_name, on_incremental, resolve


@pytest.mark.parametrize("source, name", [
    ("song.mid", "song_emo.mid"),
    ("Song Final.MID", "Song Final_emo.mid"),
    ("quartet.midi", "quartet_emo.mid"),
    ("take", "take_emo.mid"),
    ("my.song.v2.mid", "my.song.v2_emo.mid"),
])
def test_default_name(source, name):
    assert default_name(source) == name


@pytest.mark.parametrize("name, with_number", [
    ("song_emo.mid", "song_emo_001.mid"),       # none yet: 001 is added
    ("song_emo_003.mid", "song_emo_003.mid"),   # one is there: it stays
    ("song_2024.mid", "song_2024.mid"),         # four digits are a number too
    ("song_12.mid", "song_12_001.mid"),         # two digits are not
    ("song", "song_001"),
])
def test_incremental_on_adds_001_once(name, with_number):
    assert on_incremental(name) == with_number


@pytest.mark.parametrize("name, next_name", [
    ("song_emo_001.mid", "song_emo_002.mid"),
    ("song_emo_009.mid", "song_emo_010.mid"),
    ("song_emo_999.mid", "song_emo_1000.mid"),
    ("song_emo.mid", "song_emo_001.mid"),       # nothing to count up: it begins
])
def test_bump(name, next_name):
    assert bump(name) == next_name


def test_resolve_plain_keeps_the_name_and_writes_over(tmp_path):
    (tmp_path / "song_emo.mid").write_bytes(b"old")
    assert resolve(tmp_path, "song_emo.mid", False, None) == SaveName("song_emo.mid", "song_emo.mid")


def test_resolve_incremental_begins_at_001(tmp_path):
    assert resolve(tmp_path, "song_emo.mid", True, None) == SaveName("song_emo_001.mid", "song_emo_002.mid")


def test_resolve_incremental_gives_the_next_free_number(tmp_path):
    for taken in ("song_emo_001.mid", "song_emo_002.mid"):
        (tmp_path / taken).write_bytes(b"old")
    assert resolve(tmp_path, "song_emo_001.mid", True, None) == SaveName("song_emo_003.mid", "song_emo_004.mid")


def test_resolve_incremental_keeps_a_number_that_is_free(tmp_path):
    assert resolve(tmp_path, "song_emo_007.mid", True, None) == SaveName("song_emo_007.mid", "song_emo_008.mid")


def test_the_source_is_never_the_target(tmp_path):
    source = tmp_path / "song.mid"
    source.write_bytes(b"source")
    with pytest.raises(BadSaveName, match="source"):
        resolve(tmp_path, "song.mid", False, source)
    with pytest.raises(BadSaveName):
        resolve(tmp_path, "SONG.MID", False, source)  # the same file on Windows and macOS
    assert resolve(tmp_path, "song_emo.mid", False, source).final == "song_emo.mid"


def test_incremental_steps_past_the_source(tmp_path):
    source = tmp_path / "song_001.mid"
    source.write_bytes(b"source")
    assert resolve(tmp_path, "song_001.mid", True, source) == SaveName("song_002.mid", "song_003.mid")


@pytest.mark.parametrize("name", ["", "   ", "a/b.mid", "a\\b.mid", "a?.mid", 'a".mid', "a:b.mid", "a*.mid",
                                  "<a>.mid", "a|b.mid", "..", ".mid"])
def test_bad_names(tmp_path, name):
    with pytest.raises(BadSaveName):
        resolve(tmp_path, name, False, None)


@pytest.mark.parametrize("name, final", [("take", "take.mid"), ("take.txt", "take.txt.mid"), ("take.MIDI", "take.MIDI"),
                                         ("  take.mid  ", "take.mid")])
def test_an_extension_is_added_and_blanks_around_go(tmp_path, name, final):
    assert resolve(tmp_path, name, False, None).final == final
