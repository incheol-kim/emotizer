"""The command line: `string-emotizer`.

    string-emotizer serve [piece.mid] [--port 5860]      the page in the browser
    string-emotizer piece.mid 5860                       the same, short: without a command the words are for the
                                                         page (a file to open, and a bare number is the port)
    string-emotizer list piece.mid                       the tracks, with their numbers
    string-emotizer render piece.mid 1:EV 2:EM 3:V aggressive
                                                         track 1's E and V, track 2's E and M, track 3's
                                                         V, rendered strongly, into piece_emo.mid
"""

import argparse
import dataclasses
import re
import sys
import webbrowser
from pathlib import Path

from . import __version__, libraries, personal
from .instruments import INSTRUMENTS, LABELS
from .midi_io import Document, UnsupportedMidi, parse_midi, write_midi
from .naming import default_name, same_file
from .project import (ATTRS, DEFAULT_CC, GENERIC, INTENSITIES, STRENGTHS, ProjectState, apply_render, default_state,
                      has_own_curve, strength, strength_said)
from .render import model, render
from .render.analysis import FAMILY
from .render.features import in_range
from .render.style import GENERAL
from .server import DEFAULT_PORT, make_server
from .tempo import BPM_RANGE
from .userdata import home

_TRACK_WORD = re.compile(r"(\d+|all):([EMV]+)", re.IGNORECASE)
ALL = "all"  # in the place of a track number: every track that is taken for a string instrument
_NUMBER = re.compile(r"\d+\.?\d*|\.\d+")  # a strength written as a number: 0.6, .6, 1
_A_STRENGTH = f"one of {', '.join(INTENSITIES)}, or a number from 0 to 1 (extreme is 1)"


class _Refused(Exception):
    """What was asked cannot be done; the message says why."""


_COMMANDS = ("serve", "list", "render")


def shorthand(words: list[str]) -> list[str]:
    """The words as the program takes them. Without a command they are for the page, which is
    what run.bat is mostly started for: a MIDI file to open and, as a bare number, the port
    (run.bat piece.mid 5860). After `serve` a bare number is the port too."""
    if not words or words[0] in ("-h", "--help", "--version", *_COMMANDS[1:]):
        return list(words)
    rest = words[1:] if words[0] == "serve" else words
    page = ["serve"]
    for place, word in enumerate(rest):
        bare_number = word.isdecimal() and (place == 0 or rest[place - 1] != "--port")
        page += ["--port", word] if bare_number else [word]
    return page


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="string-emotizer",
        description="Draws expression (E, CC11), modulation (M, CC1) and vibrato (V, CC21) curves onto the string tracks of a MIDI file.",
        epilog="Without a command the words are for the page: 'string-emotizer piece.mid 5860' is short for "
               "'string-emotizer serve piece.mid --port 5860'.",
    )
    parser.add_argument("--version", action="version", version=f"string-emotizer {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="command")

    serving = commands.add_parser("serve", help="the page: open it in the browser and work there")
    serving.add_argument("file", nargs="?", help="a MIDI file the page opens at once")
    serving.add_argument("--port", type=int, default=DEFAULT_PORT,
                         help=f"the port to listen on ({DEFAULT_PORT}); a bare number after the file means the same")
    serving.add_argument("--no-open", action="store_true", help="do not open the browser")

    listing = commands.add_parser("list", help="the tracks of a file with their numbers, instruments and the curves the file has")
    listing.add_argument("file")

    rendering = commands.add_parser(
        "render", help="render tracks of a file and write the result beside it",
        description="Renders the named attributes of the named tracks and writes <name>_emo.mid beside the file. "
                    "A track that is not named is left as it is; of a named track, a curve the file has for an "
                    "attribute that is not named is kept. What the program takes each track for (its instrument, "
                    "one player or a section) is shown by: string-emotizer list <file>.")
    rendering.add_argument("file")
    rendering.add_argument("what", nargs="+", metavar="N:EMV | strength",
                           help=f"a track number with the attributes to render (1:EV; all:EMV for every string track), any "
                                f"number of them, and at most one strength, of E, M and V together: {_A_STRENGTH}; "
                                f"normal (0.53) when left out; or all for a file of each of the five names")
    rendering.add_argument("--em", metavar="STRENGTH",
                           help="the strength of E and M alone, when it is not to be the vibrato's too (not beside a "
                                "strength written bare): a name or a number, or all for a file of each name")
    rendering.add_argument("--v", metavar="STRENGTH",
                           help="the strength of the vibrato alone (normal when left out; not beside a strength written "
                                "bare): a name or a number, or all for a file of each name (with --em all: twenty-five files)")
    rendering.add_argument("-o", "--output", metavar="FILE", help="the file to write (not with all)")
    rendering.add_argument("--freeze", default="", metavar="N:EMV,...",
                           help="attributes that take part in the computation and keep the file's own curve (all:M: of every rendered track)")
    rendering.add_argument("--inst", default="", metavar="N=INSTRUMENT,...",
                           help=f"the instrument of a track when the guess is wrong: {', '.join(INSTRUMENTS)}")
    rendering.add_argument("--cc", default="", metavar="E=11,M=1,V=21", help="other controller numbers")
    rendering.add_argument("--solo", default="", metavar="N,...",
                           help="tracks that are one player, when the guess is wrong (all: every rendered track)")
    rendering.add_argument("--section", default="", metavar="N,...",
                           help="tracks that are a section, when the guess is wrong (all: every rendered track)")
    rendering.add_argument("--emphasis", "--contrast", dest="emphasis", type=float, default=0.0, metavar="0..1",
                           help="the page's solo emphasis: how differently a solo player is drawn from a section "
                                "(0, the usual: no difference; --contrast is its older name)")
    rendering.add_argument("--attack", type=float, default=0.5, metavar="0..1",
                           help="how the notes are begun, from 0 (fast: louder from the start) to 1 (slow: from lower, "
                                "drawn up over a longer time); 0.5, the usual: as the engine draws them. Long notes take "
                                "it, short ones do not")
    rendering.add_argument("--release", type=float, default=0.5, metavar="0..1",
                           help="how the notes are ended, from 0 (fast: held longer, ending less low) to 1 (slow: dying "
                                "away earlier and further); 0.5, the usual: as the engine draws them")
    rendering.add_argument("--bpm", type=float, metavar="BEATS",
                           help="the tempo the piece begins at, in beats a minute, when it is not what the file says "
                                "(the page's BPM): the render draws for it and the file is written at it; the file's "
                                "changes of tempo follow in proportion (string-emotizer list says the file's tempo)")
    rendering.add_argument("--library", default="", metavar="NAME | N=NAME,...",
                           help="the measured library the curves are written for: one for every track, or track by track "
                                "(libraries are added and measured in the page)")
    rendering.add_argument("--personal", choices=("rule", "neural"),
                           help="draw by the owner's own style: its numbers (rule), or those and the owner's model (neural); "
                                "the style is learned in the page")
    return parser


def _utf8_output() -> None:
    """A Korean file name through a pipe: without this a Windows Python writes it in the code page."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def _open(file: str, cc=None) -> tuple[Path, bytes, Document, ProjectState]:
    path = Path(file)
    try:
        data = path.read_bytes()
    except OSError as error:
        raise _Refused(f"{path}: cannot be read ({error.strerror or error})") from error
    try:
        doc = parse_midi(data)
    except UnsupportedMidi as error:
        raise _Refused(f"{path.name}: {error}") from error
    if not doc.tracks:
        raise _Refused(f"{path.name}: no track of this MIDI file has notes")
    return path, data, doc, default_state(doc, cc)


def _instrument(state: ProjectState, id: str) -> str:
    track = state.tracks[id]
    return LABELS[track.instrument] + (" ?" if track.guessed else "")


def _list(args) -> int:
    path, _, doc, state = _open(args.file)
    seconds = float(doc.tempo.seconds(doc.length))
    changes = len(doc.tempo.changes) - 1
    print(f"{path.name}: {len(doc.tracks)} tracks with notes, {int(seconds // 60)}:{seconds % 60:04.1f}, "
          f"{round(doc.tempo.bpm, 2):g} bpm" + (f" at the start ({changes} changes of tempo)" if changes else ""))
    rows = [("#", "name", "instrument", "player", "notes", *(f"{a} (CC{state.cc[a]})" for a in ATTRS), "string?")]
    for track in doc.tracks:
        own = []
        for a in ATTRS:
            events = state.lanes[track.id][a].events
            own.append("curve" if has_own_curve(events) else "value" if events else "-")
        # the notes that are music for this instrument, and how many more the file holds that are not
        music = sum(place not in track.aside and note.dur > 0 and bool(in_range(note.pitch, FAMILY[state.tracks[track.id].instrument]))
                    for place, note in enumerate(track.notes))
        others = len(track.notes) - music
        rows.append((str(track.number), track.name or "(no name)", _instrument(state, track.id),
                     "solo" if state.tracks[track.id].solo else "section", f"{music} +{others}" if others else str(music), *own,
                     "yes" if state.tracks[track.id].on else "no"))
    widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]))]
    for row in rows:
        print(" ".join(cell.rjust(width) if column in (0, 4) else cell.ljust(width)
                       for column, (cell, width) in enumerate(zip(row, widths))).rstrip())
    print(f"? : the instrument was guessed from the program number or the range (render --inst 3=va sets it: {', '.join(INSTRUMENTS)}); "
          "solo or section is a guess too (--solo 1,2 --section 3 set it), and matters only with a solo emphasis (--emphasis 0..1); "
          "+N: notes that are no music (key switches, a note that holds the place): left out of the computation, saved as they came; "
          "string?: no: named as another instrument, or on the drum channel: all:EMV does not name it (its number does)")
    return 0


def _track_words(words: list[str], what_for: str) -> dict[int | str, set[str]]:
    """["1:EV", "2:m", "all:V"] -> {1: {"E", "V"}, 2: {"M"}, ALL: {"V"}}."""
    found: dict[int | str, set[str]] = {}
    for word in words:
        match = _TRACK_WORD.fullmatch(word)
        if not match:
            raise _Refused(f"'{word}' is not a track with attributes to {what_for} (written as 1:EV)")
        number = ALL if match.group(1).lower() == ALL else int(match.group(1))
        if number in found:
            raise _Refused(f"{'all' if number == ALL else f'track {number}'} is named twice")
        found[number] = set(match.group(2).upper())
    return found


def _spread(found: dict[int | str, set[str]], over: list[int]) -> dict[int, set[str]]:
    """What "all" stands for put in its place: the tracks `over`. A track that is also named by
    its number is as its number says."""
    if ALL not in found:
        return found
    return {**{number: set(found[ALL]) for number in over}, **{number: said for number, said in found.items() if number != ALL}}


def _strength(word: str, option: str = "") -> float | str:
    """A strength as it was written: its number (a name is the number it stands at), or "all"."""
    word = word.lower()
    if word == ALL:
        return ALL
    try:
        return strength(float(word) if _NUMBER.fullmatch(word) else word)
    except ValueError:
        raise _Refused(f"{option} {word}: a strength is {_A_STRENGTH}, or all".strip()) from None


def _what(words: list[str]) -> tuple[dict[int | str, set[str]], str | None]:
    """The words after the file: the tracks with their attributes, and the strength if one is
    written (None: not written)."""
    def says_a_strength(word: str) -> bool:
        return word.lower() in (*INTENSITIES, ALL) or bool(_NUMBER.fullmatch(word))

    strengths = [word.lower() for word in words if says_a_strength(word)]
    if len(strengths) > 1:
        raise _Refused(f"two strengths were given: {' and '.join(strengths)}")
    others = [word for word in words if not says_a_strength(word)]
    for word in others:
        if not _TRACK_WORD.fullmatch(word):
            raise _Refused(f"'{word}' is neither a track with its attributes (written as 1:EV) nor a strength "
                           f"({_A_STRENGTH}, or all)")
    if not others:
        raise _Refused("name at least one track with the attributes to render, as 1:EV")
    return _track_words(others, "render"), strengths[0] if strengths else None


def _numbers(text: str) -> dict[str, int]:
    """"V=2,E=7" -> the controller numbers with those two changed."""
    cc = dict(DEFAULT_CC)
    for part in filter(None, text.split(",")):
        attribute, _, number = part.partition("=")
        attribute = attribute.strip().upper()
        if attribute not in ATTRS:
            raise _Refused(f"'{part}': --cc takes E, M and V, as E=11,M=1,V=21")
        if not number.strip().isdecimal() or int(number) > 119:
            raise _Refused(f"'{number.strip()}' is not a controller number that can carry a curve "
                           f"(0 to 119; 120 to 127 are channel mode messages)")
        cc[attribute] = int(number)
    shared = sorted(number for number in set(cc.values()) if list(cc.values()).count(number) > 1)
    if shared:
        raise _Refused(f"controller {shared[0]} is given to two attributes: they must have different numbers")
    return cc


def _render(args) -> int:
    tracks, bare = _what(args.what)
    # The strengths, each a number from 0 to 1 (a name is the number it stands at) or all. One
    # written bare is that of E, M and V together (all: a file for each named strength, the three
    # alike in it). --em and --v say them apart; what is not said is normal. The two ways are not
    # mixed: "aggressive --v subtle" would say two things of the vibrato.
    apart = [_strength(value, option) if value is not None else None for option, value in (("--em", args.em), ("--v", args.v))]
    if bare and (args.em or args.v):
        raise _Refused(f"'{bare}' written bare is the strength of E, M and V together: it cannot stand beside --em or "
                       f"--v. Say each with its option (--em {args.em or bare} --v {args.v or bare}), or the one strength alone")
    dynamics, vibrato = (_strength(bare),) * 2 if bare else [STRENGTHS["normal"] if one is None else one for one in apart]
    frozen = _track_words([word for word in args.freeze.split(",") if word], "freeze")
    path, data, doc, state = _open(args.file, _numbers(args.cc))
    id_of = {track.number: track.id for track in doc.tracks}
    # "all" is every track the program takes for a string instrument (as the page opens the file),
    # and in --freeze, --solo and --section every track that is rendered.
    if ALL in tracks:
        strings = [track.number for track in doc.tracks if state.tracks[track.id].on]
        if not strings:
            raise _Refused("all: no track of this file is taken for a string instrument (string-emotizer list shows "
                           "what each is taken for; name the tracks by their numbers)")
        tracks = _spread(tracks, strings)
    frozen = _spread(frozen, sorted(tracks))

    def known(number: int) -> str:
        if number not in id_of:
            raise _Refused(f"there is no track {number}: the file's tracks with notes are 1 to {len(doc.tracks)} "
                           f"(string-emotizer list shows them)")
        return id_of[number]

    # Only the named tracks are on. A named attribute is rendered, also over a curve of the file;
    # an attribute that is not named is out of use, and whatever the file has for it is kept (a
    # single starting value too: nothing is cleared that was not asked for).
    for track in state.tracks.values():
        track.on = False
    for number, attributes in tracks.items():
        id = known(number)
        track = state.tracks[id]
        track.on = True
        for a in ATTRS:
            track.use[a] = a in attributes
            track.freeze[a] = a not in attributes and bool(state.lanes[id][a].events)
    for number, attributes in frozen.items():
        if number not in tracks:
            raise _Refused(f"track {number} is not rendered, so nothing of it can be frozen (--freeze {number}:...)")
        for a in attributes:
            state.tracks[known(number)].use[a] = True
            state.tracks[known(number)].freeze[a] = True
    for part in filter(None, args.inst.split(",")):
        number, _, instrument = part.partition("=")
        instrument = instrument.strip().lower()
        if not number.strip().isdecimal():
            raise _Refused(f"'{part}': --inst takes a track number and an instrument, as 1=vn1")
        if instrument not in INSTRUMENTS:
            raise _Refused(f"'{instrument}' is not an instrument ({', '.join(INSTRUMENTS)})")
        state.tracks[known(int(number))].instrument = instrument
        state.tracks[known(int(number))].guessed = False

    # The tempo, when it is not the file's.
    if args.bpm is not None:
        try:
            doc.tempo.at_bpm(args.bpm)
        except ValueError:
            raise _Refused(f"--bpm {args.bpm:g}: a tempo is {BPM_RANGE[0]:g} to {BPM_RANGE[1]:g} beats a minute "
                           f"(the file begins at {doc.tempo.bpm:.5g})") from None
        state.bpm = args.bpm

    # How the notes are begun and ended.
    for option in ("attack", "release"):
        value = getattr(args, option)
        if not 0 <= value <= 1:  # (a NaN is not between them either)
            raise _Refused(f"--{option} {value:g}: between 0 (fast) and 1 (slow); 0.5 is as the engine draws the notes")
        setattr(state, option, value)

    # One player or a section, and how different the two are to be.
    if not 0 <= args.emphasis <= 1:
        raise _Refused(f"--emphasis {args.emphasis:g}: the solo emphasis is between 0 and 1")
    state.solo_contrast = args.emphasis
    said = {option: [word.strip() for word in (getattr(args, option[2:]) or "").split(",") if word.strip()]
            for option in ("--solo", "--section")}
    if all(any(word.lower() == ALL for word in words) for words in said.values()):
        raise _Refused("all is named both with --solo and with --section")
    for option, solo in (("--solo", True), ("--section", False)):  # first what is said of all, then track by track
        if any(word.lower() == ALL for word in said[option]):
            for number in tracks:
                state.tracks[known(number)].solo = solo
    chosen = {}
    for option, solo in (("--solo", True), ("--section", False)):
        for word in said[option]:
            if word.lower() == ALL:
                continue
            if not word.isdecimal():
                raise _Refused(f"'{word}': {option} takes track numbers, as 1,3 (or all)")
            id = known(int(word))
            if chosen.get(id, solo) != solo:
                raise _Refused(f"track {int(word)} is named both with --solo and with --section")
            chosen[id] = solo
            state.tracks[id].solo = solo

    # The library each rendered track is written for, and the owner's style.
    def library(name: str) -> str:
        name = name.strip()
        return GENERIC if name.casefold() == GENERIC else name  # (generic is generic however it is written)

    if args.library and "=" not in args.library:
        for number in tracks:
            state.tracks[known(number)].library = library(args.library)
    else:
        for part in filter(None, args.library.split(",")):
            number, _, name = part.partition("=")
            if not number.strip().isdecimal() or not name.strip():
                raise _Refused(f"'{part}': --library takes a name for every track, or a track number and a name, as 1=My Strings")
            state.tracks[known(int(number))].library = library(name)
    responses = {}
    for name in sorted({state.tracks[known(number)].library for number in tracks} - {GENERIC}):
        responses[name] = libraries.response(home(), name)
        if responses[name] is None:
            raise _Refused(f"the library '{name}' is not there or was not measured (libraries are added and measured in the page)")
    style = GENERAL
    if args.personal:
        state.personal = args.personal
        style = personal.style_for(home(), args.personal)
        if not personal.has_style(home()):
            raise _Refused("--personal: nothing was learned yet (put your files into the material folder and press "
                           "'style learn' in the page)")
        if args.personal == "neural" and not model.available(style.model):
            raise _Refused("--personal neural: no model of your own was trained yet (the page trains one when there is "
                           "enough material); --personal rule draws by the numbers that were learned")

    # The files to write, each with its two strengths: <name>_emo.mid, or with all one for each
    # strength, named after it (_subtle: the three alike; _em-subtle, _v-subtle: the one that was
    # asked for in all its strengths).
    if ALL in (dynamics, vibrato):
        if args.output:
            raise _Refused("with all, a file is written for each strength, and -o cannot name them")
        stem = default_name(path.name)[:-len(".mid")]
        if bare:
            jobs = [(place, place, path.with_name(f"{stem}_{name}.mid")) for name, place in STRENGTHS.items()]
        else:  # (a file is named after the strengths that were asked for in all: the five names)
            named = list(STRENGTHS.items())
            jobs = [(one, other, path.with_name(stem + (f"_em-{em}" if dynamics == ALL else "")
                                                + (f"_v-{v}" if vibrato == ALL else "") + ".mid"))
                    for em, one in (named if dynamics == ALL else [(None, dynamics)])
                    for v, other in (named if vibrato == ALL else [(None, vibrato)])]
    else:
        target = Path(args.output) if args.output else path.with_name(default_name(path.name))
        if not re.search(r"\.midi?$", target.name, re.IGNORECASE):
            target = target.with_name(target.name + ".mid")
        jobs = [(dynamics, vibrato, target)]
    for _, _, target in jobs:
        if same_file(target, path):
            raise _Refused(f"{target} is the source file: the source is never written over")
        if not target.parent.is_dir():
            raise _Refused(f"{target.parent}: no such folder")

    # Everything is computed before anything is written, so that a failure leaves no half of the files.
    def rendered_at(one: float, other: float) -> dict:
        state.intensity, state.vibrato_intensity = one, other
        return render(doc, state, style=style, responses=responses)

    # E and M do not depend on the vibrato's strength, nor the vibrato on theirs. Where the files
    # are every pair of the strengths (twenty-five), each strength is rendered once and a file
    # takes its E and M from the one and its V from the other; else each file is rendered as it is.
    of_dynamics, of_vibrato = list(dict.fromkeys(job[0] for job in jobs)), list(dict.fromkeys(job[1] for job in jobs))
    paired = len(jobs) > len(of_dynamics) + len(of_vibrato)
    if paired:
        by_dynamics = {one: rendered_at(one, of_vibrato[0]) for one in of_dynamics}
        by_vibrato = {other: by_dynamics[of_dynamics[0]] if other == of_vibrato[0] else rendered_at(of_dynamics[0], other)
                      for other in of_vibrato}
    results = []
    for one, other, target in jobs:
        if paired:
            both = {id: {**{a: events for a, events in curves.items() if a != "V"},
                         **{a: events for a, events in by_vibrato[other][id].items() if a == "V"}}
                    for id, curves in by_dynamics[one].items()}
        else:
            both = rendered_at(one, other)
        state.intensity, state.vibrato_intensity = one, other
        lanes = apply_render(state, both)
        results.append((one, other, target, lanes, write_midi(data, dataclasses.replace(state, lanes=lanes))))
    for place, (one, other, target, lanes, written) in enumerate(results):
        try:
            target.write_bytes(written)
        except OSError as error:
            raise _Refused(f"{target}: cannot be written ({error.strerror or error}); is it open in another program?") from error
        print(f"wrote {target}  (E and M {strength_said(one)}, V {strength_said(other)}; "
              f"attack {state.attack:g}, release {state.release:g}; "
              + (f"{state.bpm:g} bpm; " if doc.tempo.at_bpm(state.bpm) is not doc.tempo else "") +
              f"solo emphasis {state.solo_contrast:g}"
              + (f"; personal style: {args.personal}" if args.personal else "") + ")")
        if place > 0:
            continue  # the tracks are said once
        for number in sorted(tracks):
            id = id_of[number]
            track = state.tracks[id]
            written = [f"{a} (CC{state.cc[a]}): {len(lanes[id][a].events)} events"
                       for a in ATTRS if track.use[a] and not track.freeze[a]]
            kept = [a for a in ATTRS if track.freeze[a]]
            name = doc.tracks[number - 1].name or "(no name)"
            print(f"  {number}  {name}, {_instrument(state, id)}, {'solo' if track.solo else 'section'}, {track.library}:  {', '.join(written)}"
                  + (f"; kept as the file has it: {', '.join(kept)}" if kept else ""))
    return 0


def _serve(args) -> int:
    if not 1 <= args.port <= 65535:
        raise _Refused(f"--port {args.port}: a port is a number between 1 and 65535 (the usual one is {DEFAULT_PORT})")
    opened = _open(args.file)[0] if args.file else None  # read once here, so that a file that is none is said now
    try:
        server = make_server(args.port, opened)
    except OSError as error:
        raise _Refused(f"port {args.port} cannot be used ({error.strerror or error}); "
                       f"is another string-emotizer running? --port takes another") from error
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"String Emotizer: {url}   (Ctrl+C ends it)", flush=True)
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("ended")
    finally:
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    _utf8_output()
    parser = build_parser()
    args = parser.parse_args(shorthand(sys.argv[1:] if argv is None else argv))
    if args.command is None:
        parser.print_usage(sys.stderr)
        return 2
    try:
        return {"serve": _serve, "list": _list, "render": _render}[args.command](args)
    except _Refused as refused:
        print(f"string-emotizer: {refused}", file=sys.stderr)
        return 2
