"""Makes the manual, one file for each language: docs/manual.html (Korean), docs/manual.en.html,
docs/manual.ja.html, from docs/manual-source/ and the pictures.

    uv run python tools/dev/build_manual.py files [folder]    the two small MIDI files two of the pictures need
    uv run python tools/dev/build_manual.py [--shots folder]  builds the three manuals

The whole way, from the string folder (the pictures are taken from the page itself, by two
servers with a user folder of their own, so that nothing of one's own is touched or shown):

    uv run python tools/dev/build_manual.py files ../temp/manual-work
    STRING_EMOTIZER_HOME=../temp/home-manual uv run string-emotizer 5873 --no-open     (in a window of its own)
    STRING_EMOTIZER_HOME=../temp/home-manual uv run string-emotizer 5874 --no-open     (in another)
    node tools/dev/manual_shots.mjs http://127.0.0.1:5873/ http://127.0.0.1:5874/ --lang=ko     (and --lang=en, --lang=ja)
    uv run python tools/dev/build_manual.py

docs/manual-source/ holds shell.html (what all languages share: the frame, the looks, the script)
and the words in ko.html, en.html and ja.html, each beginning with a comment that names the
title and the few words the script says. An <img data-shot="name"> becomes the picture
<shots>/<language>/name.webp, inside the file, so that a manual is one file that can be passed on
or put on a web server as it is. {{version}} in the words becomes the version pyproject.toml
says. The manuals are made, not written: change the source.
"""

import argparse
import base64
import html
import json
import re
import sys
import tomllib
from pathlib import Path

import mido

STRING = Path(__file__).resolve().parents[2]
SOURCE = STRING / "docs" / "manual-source"
SHOTS = STRING.parent / "temp" / "manual-shots"
# The version the manual is of: the words say {{version}} where it is named (what it describes, the
# zip of that release), so that a manual never leads to another version than its own.
VERSION = tomllib.loads((STRING / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
PPQ = 480

# The languages: what each calls itself, and the file its manual is.
LANGUAGES = {"ko": ("한국어", "manual.html"), "en": ("English", "manual.en.html"), "ja": ("日本語", "manual.ja.html")}
_SAID = ("title", "description", "contents", "back", "next", "auto", "stop")  # what a language's words name at their head


def midi(tracks: list[dict]) -> mido.MidiFile:
    """A MIDI file of `tracks`: each a name, notes as (beat, beats, pitch, velocity), and
    controller curves as {number: [(beat, value), ...]}."""
    made = mido.MidiFile(type=1, ticks_per_beat=PPQ)
    made.tracks.append(mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=500000, time=0)]))
    for channel, track in enumerate(tracks):
        events = []
        for beat, beats, pitch, velocity in track["notes"]:
            events.append((round(beat * PPQ), 1, mido.Message("note_on", note=pitch, velocity=velocity, channel=channel)))
            events.append((round((beat + beats) * PPQ), 0, mido.Message("note_off", note=pitch, velocity=0, channel=channel)))
        for number, curve in track.get("cc", {}).items():
            events += [(round(beat * PPQ), 0, mido.Message("control_change", control=number, value=value, channel=channel))
                       for beat, value in curve]
        events.sort(key=lambda event: event[:2])
        written, last = mido.MidiTrack([mido.MetaMessage("track_name", name=track["name"], time=0)]), 0
        for tick, _, message in events:
            written.append(message.copy(time=tick - last))
            last = tick
        made.tracks.append(written)
    return made


def files(folder: Path) -> None:
    """The two small files: one with key switches and a note that holds the place, one whose
    viola has an expression curve of its own."""
    folder.mkdir(parents=True, exist_ok=True)
    tune = [(4 + i, 1, 67 + [0, 2, 4, 5, 7, 5, 4, 2][i % 8], 80) for i in range(16)]
    midi([
        {"name": "Violin 1", "notes": [(0, 0.25, 24, 100), *tune[:8], (11.75, 0.25, 26, 100), *tune[8:]]},
        {"name": "Cello", "notes": [(0, 0.5, 12, 1), *[(4 + i * 4, 4, 48 + (i % 2) * 5, 70) for i in range(4)]]},
    ]).save(folder / "key-switches.mid")
    curve = [(i * 0.5, 40 + int(40 * abs(((i % 16) - 8) / 8))) for i in range(40)]
    midi([
        {"name": "Violin 1", "notes": [(i * 2, 2, 72 + [0, 2, 4, 5][i % 4], 80) for i in range(10)]},
        {"name": "Violin 2", "notes": [(i * 2, 2, 67 + [0, 2][i % 2], 70) for i in range(10)]},
        {"name": "Viola", "notes": [(i * 4, 4, 60, 70) for i in range(5)], "cc": {11: curve}},
        {"name": "Cello", "notes": [(i * 4, 4, 48, 70) for i in range(5)]},
    ]).save(folder / "with-curve.mid")
    print(f"key-switches.mid and with-curve.mid written into {folder}")


def words_of(language: str) -> tuple[dict[str, str], str, str]:
    """A language's words: (what its head names, the list of contents, the main part)."""
    text = (SOURCE / f"{language}.html").read_text(encoding="utf-8")
    head, rest = text.split("-->", 1)
    said = dict(line.split(": ", 1) for line in head.splitlines() if line.split(": ", 1)[0] in _SAID)
    missing = [name for name in _SAID if name not in said]
    if missing:
        sys.exit(f"{language}.html does not name: {', '.join(missing)}")
    nav, main = rest.split("<!-- main -->\n", 1)
    return said, nav.split("<!-- nav -->\n", 1)[1], main


def assembled(language: str) -> str:
    """A language's manual without its pictures: the shell with that language's words in it."""
    said, nav, main = words_of(language)
    switch = "".join(f'<a href="{file}" lang="{code}" hreflang="{code}"' + (' aria-current="true"' if code == language else "") + f">{name}</a>"
                     for code, (name, file) in LANGUAGES.items())
    made = (SOURCE / "shell.html").read_text(encoding="utf-8")
    # (what the shell says of itself is said otherwise in what is made from it)
    made = re.sub(r"<!--\s*What the manuals in all languages share:.*?-->",
                  "<!-- Made by tools/dev/build_manual.py from docs/manual-source/: change those files, not this one. -->",
                  made, count=1, flags=re.DOTALL)
    for name, value in (("lang", language), ("title", html.escape(said["title"])), ("description", html.escape(said["description"], quote=True)),
                        ("contents", html.escape(said["contents"], quote=True)),
                        ("languages", f'  <div class="languages">{switch}</div>'), ("nav", nav), ("main", main),
                        ("words", json.dumps({name: said[name] for name in ("back", "next", "auto", "stop")}, ensure_ascii=False)),
                        ("version", VERSION)):
        made = made.replace("{{" + name + "}}", value)
    return made


def build(language: str, shots: Path) -> None:
    sizes = json.loads((shots / language / "index.json").read_text(encoding="utf-8"))
    used, missing = [], []

    def picture(found: re.Match) -> str:
        name = found.group(1)
        file = shots / language / f"{name}.webp"
        if not file.exists() or name not in sizes:
            missing.append(name)
            return found.group(0)
        used.append(name)
        width, height = sizes[name]
        return f'src="data:image/webp;base64,{base64.b64encode(file.read_bytes()).decode("ascii")}" width="{width}" height="{height}"'

    made = re.sub(r'data-shot="([\w-]+)"', picture, assembled(language))
    if missing:
        sys.exit(f"pictures the manual names are not in {shots / language}: {', '.join(missing)} "
                 f"(tools/dev/manual_shots.mjs --lang={language} takes them)")
    target = STRING / "docs" / LANGUAGES[language][1]
    target.write_text(made, encoding="utf-8", newline="\n")
    left = sorted(set(sizes) - set(used))
    print(f"{target.name}: {len(made.encode('utf-8')) / 1e6:.1f} MB, {len(used)} pictures"
          + (f" (taken but not used: {', '.join(left)})" if left else ""))


def main() -> None:
    parser = argparse.ArgumentParser(description="Builds the manuals (docs/manual*.html) from docs/manual-source/ and the pictures.")
    parser.add_argument("what", nargs="?", choices=("files",), help="files: write the two small MIDI files the pictures need")
    parser.add_argument("folder", nargs="?", help="with files: where to write them")
    parser.add_argument("--shots", default=str(SHOTS), help="the folder of the pictures: a folder for each language in it, with its index.json")
    parser.add_argument("--only", choices=tuple(LANGUAGES), help="build this language's manual alone")
    args = parser.parse_args()
    if args.what == "files":
        files(Path(args.folder) if args.folder else STRING.parent / "temp" / "manual-work")
        return
    for language in ([args.only] if args.only else LANGUAGES):
        build(language, Path(args.shots))


if __name__ == "__main__":
    main()
