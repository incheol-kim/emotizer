"""A picture of what the engine means for a piece: for every track its notes, the role the
analysis gives it (a band of colour), its combined dynamics curve and its vibrato depth, and
under them the arc of the whole.

    uv run python look.py <file.mid> [--from SECONDS] [--to SECONDS] [--tracks 1,2,3] [--out PNG]

All tracks are taken as on with everything in use, unless --tracks names some.
"""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from string_emotizer.midi_io import parse_midi
from string_emotizer.project import default_state, groups
from string_emotizer.render.analysis import analyse
from string_emotizer.render.engine import intents
from string_emotizer.render.features import ROLES

ROLE_COLOUR = {"main_melody": "#e0a458", "sub_melody": "#6fb1e0", "pad": "#9fb3c8", "bass": "#8fcf7a"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("file")
    parser.add_argument("--from", dest="start", type=float, default=0.0)
    parser.add_argument("--to", dest="end", type=float, default=None)
    parser.add_argument("--tracks", default="")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    doc = parse_midi(Path(args.file).read_bytes())
    state = default_state(doc)
    for track_state in state.tracks.values():
        track_state.freeze = {a: False for a in "EMV"}
    if args.tracks:
        wanted = {int(n) for n in args.tracks.split(",")}
        for track in doc.tracks:
            state.tracks[track.id].on = track.number in wanted
    dynamics, vibrato = groups(state)
    made = intents(doc, state, dynamics, vibrato)
    ctx = analyse(doc, state, dynamics)
    end = args.end or ctx.length
    shown = [track for track in doc.tracks if track.id in made]

    figure, axes = plt.subplots(len(shown) + 1, 1, figsize=(18, 2.3 * len(shown) + 1.6), sharex=True)
    for ax, track in zip(axes, shown):
        intent, line = made[track.id], ctx.lines[track.id]
        inside = (line.ends > args.start) & (line.starts < end)
        if inside.any():
            low, high = line.pitches[inside].min() - 1, line.pitches[inside].max() + 1
            for start, stop, pitch in zip(line.starts[inside], line.ends[inside], line.pitches[inside]):
                ax.plot([start, stop], [pitch, pitch], color="#3a8a55", lw=3, solid_capstyle="butt")
            ax.set_ylim(low, high)
        ax.set_yticks([])
        roles = ctx.roles[track.id]
        changes = np.flatnonzero(np.diff(roles)) + 1
        for first, last in zip(np.concatenate([[0], changes]), np.concatenate([changes, [len(roles)]])):
            ax.axvspan(ctx.t[first], ctx.t[min(last, len(roles) - 1)], ymin=0.95, ymax=1.0, color=ROLE_COLOUR[ROLES[roles[first]]])
        twin = ax.twinx()
        twin.plot(intent.t, intent.combined, color="#c33", lw=1.3, label="combined dynamics")
        twin.plot(intent.t, intent.vibrato, color="#24c", lw=0.9, label="vibrato depth")
        twin.set_ylim(0, 1)
        ax.set_title(f"{track.number}  {track.name}  ({state.tracks[track.id].instrument})", fontsize=9, loc="left")
    axes[0].figure.legend(*twin.get_legend_handles_labels(), loc="upper right", ncol=2)
    axes[-1].plot(ctx.t, ctx.arc, color="#555")
    axes[-1].set_ylim(-1, 1)
    axes[-1].set_title("the arc of the whole   ·   role bands: " + ", ".join(f"{role} {colour}" for role, colour in ROLE_COLOUR.items()),
                       fontsize=9, loc="left")
    axes[-1].set_xlim(args.start, end)
    figure.tight_layout()
    out = Path(args.out or Path(__file__).parent / "runs" / "look" / (Path(args.file).stem + ".png"))
    out.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(out, dpi=75)
    print(out)


if __name__ == "__main__":
    main()
