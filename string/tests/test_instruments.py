import pytest

from string_emotizer.instruments import INSTRUMENTS, LABELS, assign_instruments
from string_emotizer.midi_io import Note, Track


def track(name, program=None, low=60, high=72, id="1"):
    notes = (Note(0, 480, low, 80, 0), Note(480, 480, high, 80, 0))
    return Track(id=id, number=int(id), name=name, program=program, channels=(0,), notes=notes, cc={})


@pytest.mark.parametrize("name, expected", [
    ("Violin I", "vn1"), ("Vn1", "vn1"), ("1st Vn", "vn1"), ("Vln. 1", "vn1"), ("Violins 2", "vn2"),
    ("VIOLIN II", "vn2"), ("Violin 2", "vn2"), ("Second Violin", "vn2"), ("Violino primo", "vn1"),
    ("violiniI:one", "vn1"), ("violiniII:one", "vn2"), ("violino2:violinoii", "vn2"), (":SoloViolinII", "vn2"),
    ("ViolinI:", "vn1"), ("ViolinII:", "vn2"), ("violinI", "vn1"), ("violinII", "vn2"),
    ("Vl", "vn1"), ("Va", "va"), ("Vla", "va"), ("Viola", "va"), ("viole:one", "va"), ("Bratsche", "va"),
    ("Viola:", "va"), (":Viola", "va"),
    ("Vc", "vc"), ("Cello", "vc"), ("Violoncello", "vc"), ("violoncelli:one", "vc"), ("violoncelloStaff:", "vc"),
    ("Cello:", "vc"), ("Celli", "vc"),
    ("Cb", "cb"), ("DB", "cb"), ("Contrabass", "cb"), ("Double Bass", "cb"), ("contrabassi:contrabassi", "cb"),
    ("contrabassoStaff:", "cb"), ("Kontrabass", "cb"), ("Violone", "cb"),
    ("바이올린 1", "vn1"), ("제2바이올린", "vn2"), ("비올라", "va"), ("첼로", "vc"), ("콘트라베이스", "cb"),
])
def test_names(name, expected):
    assert assign_instruments([track(name)]) == {"1": (expected, True)}


def test_every_instrument_has_a_label():
    assert set(LABELS) == set(INSTRUMENTS) == {"vn1", "vn2", "va", "vc", "cb"}


def test_two_plain_violins_are_first_and_second():
    found = assign_instruments([track("Violin", id="1"), track("Violin", id="2"), track("Viola", id="3")])
    assert found == {"1": ("vn1", True), "2": ("vn2", True), "3": ("va", True)}


def test_plain_violins_start_again_after_a_numbered_one():
    found = assign_instruments([
        track("", program=40, low=55, high=86, id="1"), track(":SoloViolinII", id="2"),
        track("", program=40, low=55, high=86, id="3"), track(":ViolinII", id="4"),
    ])
    assert [found[id] for id in "1234"] == [("vn1", False), ("vn2", True), ("vn1", False), ("vn2", True)]


@pytest.mark.parametrize("name, program, low, expected", [
    ("basso:", 42, 41, "vc"),        # the cello's program
    ("Bass", 43, 40, "cb"),          # the contrabass's program
    ("Bass", None, 28, "cb"),        # no program: below the cello's lowest string
    ("Bassi", None, 38, "vc"),
    ("Basses", 0, 30, "cb"),         # program 0 is what a file says that says nothing
])
def test_a_bass_line_goes_by_program_then_range(name, program, low, expected):
    assert assign_instruments([track(name, program=program, low=low)]) == {"1": (expected, True)}


@pytest.mark.parametrize("name, program", [
    ("Bassoon", 70), ("Bassoon", None), ("Bass Drum", None), ("Bass Clarinet", 71), (":Bass", 70), ("Bass", 53),
    ("Oboes:", 68), ("clarinet", 71), ("Piano", 0), ("", None), (":one", 40),
])
def test_what_is_no_string_name_is_not_taken_from_the_name(name, program):
    instrument, from_name = assign_instruments([track(name, program=program)])["1"]
    assert from_name is False and instrument in INSTRUMENTS


@pytest.mark.parametrize("program, low, expected", [
    (40, 55, "vn1"), (41, 48, "va"), (42, 36, "vc"), (43, 28, "cb"),      # the four string programs
    (41, 60, "va"),                                                       # the program before the range
    (None, 28, "cb"), (None, 36, "vc"), (None, 47, "vc"), (None, 48, "va"), (None, 54, "va"), (None, 55, "vn1"),
    (45, 30, "cb"), (48, 50, "va"), (6, 55, "vn1"),                       # other programs: by the lowest note
])
def test_no_name_goes_by_program_then_range(program, low, expected):
    assert assign_instruments([track("", program=program, low=low, high=low + 12)]) == {"1": (expected, False)}


# --- what the review of stage 1 found -------------------------------------------------------------

def test_a_format_0_files_title_is_no_instrument_name():
    # the one chunk's name is the piece's, and "(ch 2)" is the program's own addition
    found = assign_instruments([track("Violin Sonata (ch 1)", program=40, low=55, id="1"),
                                Track(id="0:1", number=2, name="Violin Sonata (ch 2)", program=0, channels=(1,),
                                      notes=(Note(0, 480, 36, 80, 1),), cc={})])
    assert found["0:1"] == ("vc", False)


@pytest.mark.parametrize("name, program", [("Contrabass Clarinet", 71), ("Clarinet in Db", 71), ("KB 1", 0)])
def test_more_names_that_are_no_strings(name, program):
    assert assign_instruments([track(name, program=program)])["1"][1] is False


# --- tracks that are named as other instruments ----------------------------------------------------

@pytest.mark.parametrize("name, other", [
    ("Oboes:", True), ("flauti:", True), ("clarinetti:", True), ("fagotti:", True), ("corni:", True), ("trombe:", True),
    ("timpani:", True), ("Trumpets:one", True), ("clarinet", True), ("Piano", True), (":Sop", True), (":Tenor", True),
    ("Flute 1", True), ("Horn in F", True), ("Harp", True), ("Triangle", True),
    ("Violin I", False), ("viole:one", False), ("Cello:", False), ("contrabassoStaff:", False),
    ("", False), (":one", False), (":Bass", False), ("Alto", False),   # nothing said, or a word a string part may bear
    ("Strings", False), ("Solo", False),
])
def test_a_name_of_another_instrument_is_known(name, other):
    from string_emotizer.instruments import named_as_other

    assert named_as_other(track(name)) is other


def test_a_format_0_files_title_names_no_other_instrument_either():
    from string_emotizer.instruments import named_as_other

    assert named_as_other(Track(id="0:1", number=1, name="Flute Sonata (ch 2)", program=0, channels=(1,),
                                notes=(Note(0, 480, 60, 80, 1),), cc={})) is False


@pytest.mark.parametrize("name, expected", [("Piano Quintet - Violin I", "vn1"), ("Violino piccolo", "vn1"),
                                            ("Violoncello piccolo", "vc"), ("Tenor Violin", "vn1"), ("Flute / Viola", "va")])
def test_a_string_named_beside_another_instruments_word_is_a_string(name, expected):
    from string_emotizer.instruments import named_as_other

    assert assign_instruments([track(name)]) == {"1": (expected, True)}
    assert named_as_other(track(name)) is False


# --- one player or a section -----------------------------------------------------------------------

def solos(specs, format=1):
    from helpers import make_midi
    from string_emotizer.instruments import guess_solo
    from string_emotizer.midi_io import parse_midi

    doc = parse_midi(make_midi(specs, format=format))
    return [guess_solo(doc.tracks, assign_instruments(doc.tracks))[track.id] for track in doc.tracks]


def strings(*names, **more):
    pitch = {"cello": 48, "bass": 36}
    return [{"name": name, "notes": [(0, 4, next((p for word, p in pitch.items() if word in name.lower()), 67), 80)], **more}
            for name in names]


def test_a_quartet_is_four_players():
    assert solos(strings("Violin 1", "Violin 2", "Viola", "Cello")) == [True, True, True, True]


def test_strings_with_a_contrabass_or_in_an_orchestra_are_sections():
    assert solos(strings("Violin 1", "Violin 2", "Viola", "Cello", "Contrabass")) == [False] * 5
    assert solos(strings("Flute", "Oboe", "Horn", "Violin 1", "Viola", "Cello")) == [False] * 6
    assert solos(strings("Clarinet", "Violin 1", "Violin 2", "Viola", "Cello"))[1:] == [True] * 4  # a clarinet quintet is chamber music


def test_a_name_says_it_before_the_company_does():
    assert solos(strings("Solo Violin", "Violins 1", "Violas", "Celli", "Contrabass")) == [True, False, False, False, False]
    assert solos(strings("Violins I", "Violin II", "Viola", "Cello")) == [False, True, True, True]
    assert solos(strings("String Quartet: Violin 1", "Flute"))[0] is True
    assert solos(strings("1st Violin section", "Viola")) == [False, True]


def test_an_ensemble_program_is_a_section():
    assert solos(strings("Violin 1", "Viola") + strings("Pad", program=48)) == [True, True, False]


def test_where_a_name_says_solo_the_others_are_the_orchestra():
    # a concerto without a contrabass track: the parts that are not called solo are sections
    assert solos(strings("Solo Violin I", "Solo Violin II", "Violin I", "Violin II", "Viola", "Cello")) == [True, True, False, False, False, False]
    # chamber music says nothing of the kind about the others
    assert solos(strings("Quartet Violin 1", "Violin 2", "Viola", "Cello")) == [True, True, True, True]


def test_key_switches_do_not_make_a_violin_a_contrabass():
    from helpers import make_midi
    from string_emotizer.midi_io import parse_midi

    tune = [(4 + i, 1, 67 + i % 5, 80) for i in range(12)]
    doc = parse_midi(make_midi([{"name": "Track 1", "notes": [(0, 0.1, 24, 80), *tune, (8, 0.1, 26, 80)]}]))
    assert assign_instruments(doc.tracks)["1"] == ("vn1", False)  # by the range of its music, not of its switches


def test_a_korean_name_says_section_either_way_it_is_spelled():
    assert solos(strings("바이올린 섹션", "Viola", "Cello")) == [False, True, True]
    assert solos(strings("바이올린 세션", "Viola", "Cello")) == [False, True, True]  # (as it is often written)
