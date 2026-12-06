"""Makes the manual as one file: docs/manual.src.html with its pictures put in -> docs/manual.html.

    uv run python tools/dev/build_manual.py files [folder]    the two small MIDI files two of the pictures need
    uv run python tools/dev/build_manual.py [--shots folder]  builds docs/manual.html

The whole way, from the string folder (the pictures are taken from the page itself, by two
servers with a user folder of their own, so that nothing of one's own is touched or shown):

    uv run python tools/dev/build_manual.py files ../temp/manual-work
    STRING_EMOTIZER_HOME=../temp/home-manual uv run string-emotizer 5873 --no-open     (in a window of its own)
    STRING_EMOTIZER_HOME=../temp/home-manual uv run string-emotizer 5874 --no-open     (in another)
    node tools/dev/manual_shots.mjs http://127.0.0.1:5873/ http://127.0.0.1:5874/
    uv run python tools/dev/build_manual.py

The words of the manual are in docs/manual.src.html: an <img data-shot="name"> there becomes the
picture <shots>/name.webp, inside the file (so that the manual is one file that can be passed on
or put on a web server as it is). docs/manual.html is made, not written: change the source.
"""

import argparse
import base64
import json
import re
import sys
from pathlib import Path

import mido

STRING = Path(__file__).resolve().parents[2]
SOURCE = STRING / "docs" / "manual.src.html"
MANUAL = STRING / "docs" / "manual.html"
SHOTS = STRING.parent / "temp" / "manual-shots"
PPQ = 480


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


def build(shots: Path) -> None:
    # (what the source says of itself is said otherwise in what is made from it)
    source = re.sub(r"<!--\s*The manual of the String Emotizer, as one file:.*?-->",
                    "<!-- Made by tools/dev/build_manual.py from docs/manual.src.html: change that file, not this one. -->",
                    SOURCE.read_text(encoding="utf-8"), count=1, flags=re.DOTALL)
    sizes = json.loads((shots / "index.json").read_text(encoding="utf-8"))
    used, missing = [], []

    def picture(found: re.Match) -> str:
        name = found.group(1)
        file = shots / f"{name}.webp"
        if not file.exists() or name not in sizes:
            missing.append(name)
            return found.group(0)
        used.append(name)
        width, height = sizes[name]
        return f'src="data:image/webp;base64,{base64.b64encode(file.read_bytes()).decode("ascii")}" width="{width}" height="{height}"'

    made = re.sub(r'data-shot="([\w-]+)"', picture, source)
    if missing:
        sys.exit(f"pictures the manual names are not in {shots}: {', '.join(missing)} (tools/dev/manual_shots.mjs takes them)")
    MANUAL.write_text(made, encoding="utf-8", newline="\n")
    left = sorted(set(sizes) - set(used))
    print(f"{MANUAL}: {len(made.encode('utf-8')) / 1e6:.1f} MB, {len(used)} pictures"
          + (f" (taken but not used: {', '.join(left)})" if left else ""))


def main() -> None:
    parser = argparse.ArgumentParser(description="Builds docs/manual.html from docs/manual.src.html and the pictures.")
    parser.add_argument("what", nargs="?", choices=("files",), help="files: write the two small MIDI files the pictures need")
    parser.add_argument("folder", nargs="?", help="with files: where to write them")
    parser.add_argument("--shots", default=str(SHOTS), help="the folder of the pictures (and their index.json)")
    args = parser.parse_args()
    if args.what == "files":
        files(Path(args.folder) if args.folder else STRING.parent / "temp" / "manual-work")
    else:
        build(Path(args.shots))


if __name__ == "__main__":
    main()
