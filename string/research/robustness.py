"""Puts every MIDI file of MID-FiLD (4,422 files as DAWs wrote them) through the program: read,
render everything anew, write, read again. Says what threw, and whether anything but the three
controllers changed. A check of the program on real files, not a test of the curves.

    uv run python robustness.py [--limit N] [--attack 0..1] [--release 0..1]

--attack and --release are the two settings of how notes are begun and ended (0.5: as the engine
draws): away from the middle every note of every file goes through render/envelope.py.
"""

import argparse
import time
import traceback
from collections import Counter

from midfild import ROOT
from string_emotizer.midi_io import parse_midi, write_midi
from string_emotizer.project import ATTRS, apply_render, default_state
from string_emotizer.render import render


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--attack", type=float, default=0.5)
    parser.add_argument("--release", type=float, default=0.5)
    args = parser.parse_args()
    files = sorted(ROOT.rglob("*.mid"))
    if args.limit:
        files = files[:args.limit]
    failures, problems, events, began = [], Counter(), 0, time.time()
    for place, path in enumerate(files):
        try:
            data = path.read_bytes()
            doc = parse_midi(data)
            state = default_state(doc)
            state.attack, state.release = args.attack, args.release
            for track in state.tracks.values():  # whatever the file brings is drawn anew
                track.on = True
                track.freeze = {a: False for a in ATTRS}
            state.lanes = apply_render(state, render(doc, state))
            written = write_midi(data, state)
            again = parse_midi(written)
            if [t.notes for t in again.tracks] != [t.notes for t in doc.tracks]:
                problems["the notes changed"] += 1
            if again.length != doc.length:
                problems["the length changed"] += 1
            if again.tempo != doc.tempo:
                problems["the tempo changed"] += 1
            numbers = set(state.cc.values())
            for before, after in zip(doc.tracks, again.tracks):
                if {n: e for n, e in before.cc.items() if n not in numbers} != {n: e for n, e in after.cc.items() if n not in numbers}:
                    problems["another controller changed"] += 1
                for a in ATTRS:
                    lane = state.lanes[before.id][a].events
                    if tuple(lane) != after.cc.get(state.cc[a], ()):
                        problems[f"{a} is not in the file as it was rendered"] += 1
                    if lane and (min(v for _, v in lane) < 0 or max(v for _, v in lane) > 127):
                        problems["a value out of range"] += 1
                    events += len(lane)
        except Exception as error:
            failures.append((path.name, f"{type(error).__name__}: {error}"))
            if len(failures) <= 3:
                traceback.print_exc()
        if (place + 1) % 500 == 0:
            print(f"{place + 1} files, {len(failures)} threw, {time.time() - began:.0f} s", flush=True)
    print(f"{len(files)} files in {time.time() - began:.0f} s: {len(failures)} threw; {events:,} events rendered")
    print("problems:", dict(problems) or "none")
    for name, said in failures[:20]:
        print("  ", name, said)


if __name__ == "__main__":
    main()
