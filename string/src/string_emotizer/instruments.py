"""Which of the five string instruments a track is: from its name when the name says it, else
from its program number and its range. The result is a first guess the owner can change."""

import re
from typing import Sequence

from .midi_io import Track

INSTRUMENTS = ("vn1", "vn2", "va", "vc", "cb")
LABELS = {"vn1": "1st Violin", "vn2": "2nd Violin", "va": "Viola", "vc": "Cello", "cb": "Contrabass"}

# Words a name is made of, in the languages scores are written in and their usual abbreviations.
_CELLO = {"violoncello", "violoncelli", "violoncelle", "violoncelles", "violoncell", "cello", "celli", "cellos",
          "vc", "vlc", "vcl", "첼로"}
_BASS = {"contrabass", "contrabasses", "contrabasso", "contrabassi", "contrabbasso", "contrabbassi", "kontrabass",
         "kontrabässe", "contrebasse", "contrebasses", "doublebass", "violone", "cb", "db",
         "콘트라베이스", "더블베이스"}
_BASS_PAIRS = {("double", "bass"), ("double", "basses"), ("contra", "bass"), ("string", "bass"),
               ("upright", "bass"), ("더블", "베이스"), ("콘트라", "베이스")}
_VIOLIN = {"violin", "violins", "violino", "violini", "violine", "violinen", "violon", "violons", "vln", "vlns",
           "vn", "vns", "vl", "geige", "geigen", "바이올린"}
_VIOLA = {"viola", "violas", "viole", "vla", "vlas", "va", "bratsche", "bratschen", "비올라"}
# A name for the lowest line that does not say which instrument plays it (and may be no string at all).
_LOW = {"bass", "basses", "basso", "bassi", "continuo"}
# A word of another instrument: a name that holds one is not a string's ("Contrabass Clarinet", "Clarinet in Db").
_NOT_STRINGS = {
    "flute", "flutes", "flauto", "flauti", "flöte", "piccolo", "oboe", "oboes", "oboi", "clarinet", "clarinets",
    "clarinetto", "clarinetti", "klarinette", "bassoon", "bassoons", "fagott", "fagotto", "fagotti", "sax", "saxophone",
    "horn", "horns", "corno", "corni", "trumpet", "trumpets", "tromba", "trombe", "trompete", "trombone", "trombones",
    "tromboni", "posaune", "tuba", "timpani", "timp", "pauken", "percussion", "drum", "drums", "triangle", "triangolo",
    "cymbals", "piatti", "harp", "arpa", "piano", "pianoforte", "klavier", "organ", "organo", "celesta", "harpsichord",
    "cembalo", "guitar", "guitars", "lute", "synth", "voice", "vocal", "choir", "chorus", "coro", "soprano", "sop",
    "tenor", "baritone",
}
# Words that name a string instrument whatever stands beside them ("Tenor Violin", "Violino
# piccolo", "Piano Quintet - Violin I"). A bass word is not among them: it also names other
# instruments ("Contrabass Clarinet").
_SURELY_STRINGS = _VIOLIN | _VIOLA | _CELLO
_FIRST = {"1", "i", "one", "first", "primo", "prima", "erste", "퍼스트"}
_SECOND = {"2", "ii", "two", "second", "secondo", "seconda", "zweite", "세컨드", "세컨"}

# One player or a section. A name that says it is believed: a word for a single player or for
# chamber music, or a word for many (a plural, "section", "tutti").
_SOLOIST = {"solo", "soloist", "solista", "principal", "concertino", "독주", "솔로"}
_ONE_PLAYER = _SOLOIST | {"quartet", "quartett", "quartetto", "quatuor", "trio", "duo", "duet", "quintet", "quintett",
                          "quintetto", "sextet", "octet"}
_MANY_PLAYERS = {"violins", "violini", "violinen", "violons", "vlns", "vns", "geigen", "violas", "viole", "vlas", "bratschen",
                 "celli", "cellos", "violoncelli", "violoncelles", "contrabasses", "contrabassi", "contrabbassi",
                 "kontrabässe", "contrebasses", "basses", "bassi", "strings", "section", "sections", "ensemble", "ens",
                 "tutti", "orchestra", "orch", "ripieno", "divisi", "div", "섹션", "세션", "합주", "스트링", "스트링스"}
# General MIDI's programs of many strings: tremolo, pizzicato, the two ensembles, the two synth strings.
_ENSEMBLE_PROGRAMS = {44, 45, 48, 49, 50, 51}
_DRUM_CHANNEL = 9

# General MIDI programs under which a line called "bass" can be a string bass: none given, 0 (what a
# file says that says nothing), the basses (32-39), the strings and string ensembles (40-51).
_MAY_BE_STRINGS = {None, 0, *range(32, 52)}


def _tokens(name: str) -> list[str]:
    """The words of a name. Of "staff:voice" (LilyPond) the staff, or the voice when there is no
    staff; "ViolinII" and "violiniI" are a word and a number, as are "Vn1" and "제2바이올린"."""
    before, _, after = name.partition(":")
    part = before.strip() or after.strip()
    part = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", part)
    part = re.sub(r"(?<=\D)(?=\d)|(?<=\d)(?=\D)", " ", part)
    return [word for word in re.split(r"[\W_]+", part.lower()) if word]


def _family(tokens: list[str], program: int | None, lowest: int) -> str | None:
    """"violin", "va", "vc" or "cb" as the name says, or None when it does not say."""
    words = set(tokens)
    if words & _NOT_STRINGS and not words & _SURELY_STRINGS:
        return None
    if words & _CELLO:
        return "vc"
    if words & _BASS or set(zip(tokens, tokens[1:])) & _BASS_PAIRS:
        return "cb"
    if words & _VIOLIN:
        return "violin"
    if words & _VIOLA:
        return "va"
    if words & _LOW and program in _MAY_BE_STRINGS:
        if program in (42, 43):
            return "vc" if program == 42 else "cb"
        return "cb" if lowest < 36 else "vc"  # 36 is the cello's lowest string
    return None


def _by_program_and_range(program: int | None, lowest: int) -> str:
    """Without a name to go by: the four string programs of General MIDI, else the lowest note
    against the instruments' lowest strings (cello C2 = 36, viola C3 = 48, violin G3 = 55)."""
    if program in (40, 41, 42, 43):
        return ("violin", "va", "vc", "cb")[program - 40]
    if lowest < 36:
        return "cb"
    if lowest < 48:
        return "vc"
    if lowest < 55:
        return "va"
    return "violin"


def _violin_number(tokens: list[str]) -> int | None:
    for word in tokens:
        if word in _FIRST:
            return 1
        if word in _SECOND:
            return 2
    return None


def named_as_other(track: Track) -> bool:
    """Whether the track's name says it is another instrument than a string (a flute, a horn, a
    voice). Such a track is opened switched off. A name that says nothing, or bears a word a
    string part may bear too ("Bass", the French "Alto"), is not taken for one."""
    if track.id.startswith("0:"):  # a format 0 file's one name is the piece's
        return False
    words = set(_tokens(track.name))
    return bool(words & _NOT_STRINGS) and not words & _SURELY_STRINGS


def assign_instruments(tracks: Sequence[Track]) -> dict[str, tuple[str, bool]]:
    """track id -> (instrument, whether the name said it).

    Violins whose name gives no number are first and second by turns in the file's order, and the
    turns begin again after a violin that has its number (two solo violins, then the orchestra's).
    """
    found = {}
    plain = "vn1"  # what the next violin without a number is
    for track in tracks:
        # A format 0 file has one name for all its channels (the piece's, as a rule): it names no instrument.
        tokens = [] if track.id.startswith("0:") else _tokens(track.name)
        # The lowest note of the music: a key switch far below it says nothing of the instrument.
        music = [note.pitch for place, note in enumerate(track.notes) if place not in track.aside]
        lowest = min(music or [note.pitch for note in track.notes])
        family = _family(tokens, track.program, lowest)
        from_name = family is not None
        if family is None:
            family = _by_program_and_range(track.program, lowest)
        if family != "violin":
            instrument = family
        else:
            number = _violin_number(tokens) if from_name else None
            if number is not None:
                instrument = "vn1" if number == 1 else "vn2"
                plain = "vn1"
            else:
                instrument = plain
                plain = "vn2" if plain == "vn1" else "vn1"
        found[track.id] = (instrument, from_name)
    return found


def guess_solo(tracks: Sequence[Track], instruments: dict[str, tuple[str, bool]]) -> dict[str, bool]:
    """track id -> whether the track is one player (True) or a section (False): a first guess the
    owner can change, and one that matters only when a difference is asked for between the two.

    A name that says it is believed, then a program of many strings. Otherwise the company
    decides: strings beside a contrabass, beside three or more other instruments or beside a part
    that is called a solo are an orchestra's sections; strings among themselves, or with one or
    two others (a clarinet quintet, a piano trio), are chamber music, a player to a part.
    """
    def words_of(track: Track) -> set[str]:
        return set() if track.id.startswith("0:") else set(_tokens(track.name))

    others = sum(named_as_other(track) or track.channels == (_DRUM_CHANNEL,) for track in tracks)
    orchestra = (others >= 3 or any(instrument == "cb" for instrument, _ in instruments.values())
                 or any(words_of(track) & _SOLOIST for track in tracks))
    found = {}
    for track in tracks:
        words = words_of(track)
        if words & _ONE_PLAYER:
            found[track.id] = True
        elif words & _MANY_PLAYERS or track.program in _ENSEMBLE_PROGRAMS:
            found[track.id] = False
        else:
            found[track.id] = not orchestra
    return found
