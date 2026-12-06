"""A first look at MID-FiLD's string samples: what the composers' CC1 curves do, and how they
relate to the notes under them. Prints figures and writes pictures into runs/explore/.

    uv run python explore_midfild.py
"""

from collections import Counter, defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from midfild import load

OUT = Path(__file__).parent / "runs" / "explore"
HZ = 20


def normalised(values: np.ndarray) -> np.ndarray:
    low, high = np.nanmin(values), np.nanmax(values)
    return (values - low) / (high - low) if high > low else np.full(len(values), 0.5)


def turns(values: np.ndarray, least: float = 0.08) -> int:
    """How often a (normalised) curve changes direction, steps smaller than `least` not counted."""
    count, direction, anchor = 0, 0, values[0]
    for value in values[1:]:
        if abs(value - anchor) < least:
            continue
        now = 1 if value > anchor else -1
        if direction and now != direction:
            count += 1
        direction, anchor = now, value
    return count


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    samples = load()
    print(f"{len(samples)} string samples with a CC1 curve")
    print("family:", Counter(s.family for s in samples).most_common())
    print("role:", Counter(s.role for s in samples).most_common())
    print("split:", Counter(s.split for s in samples).most_common())
    print(f"hours: {sum(s.length for s in samples) / 3600:.1f}, notes: {sum(len(s.starts) for s in samples)}")

    by_role = defaultdict(lambda: defaultdict(list))
    onset_window = np.arange(-0.5, 2.0, 1 / HZ)
    around_onset, around_end, around_onset_short = [], [], []
    per_note = defaultdict(list)
    shapes = Counter()
    position_curves = defaultdict(list)
    first_event, cover = [], []
    for s in samples:
        t, raw = s.curve(HZ)
        curve = normalised(raw)
        on = s.sounding(t)
        first_event.append(s.cc_times[0] - s.starts[0])
        cover.append((s.cc_times[-1] - s.cc_times[0]) / max(s.length, 1e-9))
        role = by_role[s.role]
        role["mean"].append(raw.mean())
        role["range"].append(raw.max() - raw.min())
        role["turns_per_10s"].append(turns(curve) / s.length * 10)
        role["notes_per_10s"].append(len(s.starts) / s.length * 10)
        n_turns = turns(curve)
        shapes["monotonic" if n_turns == 0 else "one turn" if n_turns == 1 else "2-3 turns" if n_turns <= 3 else "4+ turns"] += 1
        position_curves[s.role].append(np.interp(np.linspace(0, 1, 50), t / t[-1], curve))

        z_pitch = (s.pitches - s.pitches.mean()) / (s.pitches.std() + 1e-9)
        for i, (start, end) in enumerate(zip(s.starts, s.ends)):
            a, b = np.searchsorted(t, start), np.searchsorted(t, end)
            if b - a < 2:
                continue
            inside = curve[a:b]
            per_note["mean"].append(inside.mean())
            per_note["pitch_z"].append(z_pitch[i])
            per_note["dur"].append(end - start)
            per_note["slope"].append(inside[-1] - inside[0])
            per_note["peak_place"].append(np.argmax(inside) / (len(inside) - 1))
            per_note["rise_then_fall"].append(inside.max() - max(inside[0], inside[-1]))
            per_note["place"].append(start / s.length)
            gap_before = start - (s.ends[i - 1] if i else -9)
            per_note["after_rest"].append(gap_before >= 0.3)
            window = np.interp(start + onset_window, t, curve, left=np.nan, right=np.nan)
            (around_onset if end - start >= 1.0 else around_onset_short).append(window - np.nanmean(window))
            window = np.interp(end + onset_window - 1.0, t, curve, left=np.nan, right=np.nan)
            if end - start >= 1.0:
                around_end.append(window - np.nanmean(window))

    print("\nfirst CC event minus first note start (s): median %.2f, 10%% %.2f, 90%% %.2f"
          % tuple(np.percentile(first_event, [50, 10, 90])))
    print("curve shapes (direction changes, steps under 8%% of the range ignored):", dict(shapes))
    print("\nby role:        n   mean CC  range  turns/10s  notes/10s")
    for role, d in sorted(by_role.items(), key=lambda kv: -len(kv[1]["mean"])):
        print(f"  {role:14} {len(d['mean']):4d}  {np.mean(d['mean']):6.1f} {np.mean(d['range']):6.1f} "
              f"{np.mean(d['turns_per_10s']):9.2f} {np.mean(d['notes_per_10s']):9.1f}")

    note = {k: np.array(v) for k, v in per_note.items()}
    long = note["dur"] >= 1.0
    print(f"\nnotes looked at: {len(note['dur'])} (of a second or more: {long.sum()})")
    print("correlation of a note's mean level with its pitch (within the sample): %.3f" % np.corrcoef(note["mean"], note["pitch_z"])[0, 1])
    print("correlation of a note's mean level with its length: %.3f" % np.corrcoef(note["mean"], np.log(note["dur"]))[0, 1])
    print("correlation of a note's mean level with its place in the sample: %.3f" % np.corrcoef(note["mean"], note["place"])[0, 1])
    print("long notes: slope inside the note (end - start): mean %.3f, rising %.0f%%, falling %.0f%%, flat %.0f%%" % (
        note["slope"][long].mean(), 100 * (note["slope"][long] > 0.05).mean(), 100 * (note["slope"][long] < -0.05).mean(),
        100 * (np.abs(note["slope"][long]) <= 0.05).mean()))
    print("long notes with a swell inside (peak above both ends by 5%% of the range): %.0f%%" % (100 * (note["rise_then_fall"][long] > 0.05).mean()))
    print("long notes: where the peak is (0 start, 1 end): quartiles %s" % np.round(np.percentile(note["peak_place"][long], [25, 50, 75]), 2))
    print("notes after a rest of 0.3 s: slope inside mean %.3f (others %.3f)" % (
        note["slope"][note["after_rest"]].mean(), note["slope"][~note["after_rest"]].mean()))

    figure, axes = plt.subplots(1, 3, figsize=(15, 4))
    for label, data in (("notes of 1 s and more", around_onset), ("shorter notes", around_onset_short)):
        axes[0].plot(onset_window, np.nanmean(np.array(data), axis=0), label=f"{label} ({len(data)})")
    axes[0].axvline(0, color="gray", lw=0.5)
    axes[0].set_title("curve around a note's start (mean, level removed)")
    axes[0].legend()
    axes[1].plot(onset_window - 1.0, np.nanmean(np.array(around_end), axis=0))
    axes[1].axvline(0, color="gray", lw=0.5)
    axes[1].set_title("curve around a long note's end")
    for role, curves in position_curves.items():
        if len(curves) >= 50:
            axes[2].plot(np.linspace(0, 1, 50), np.mean(curves, axis=0), label=f"{role} ({len(curves)})")
    axes[2].set_title("mean normalised curve over the sample's length")
    axes[2].legend()
    figure.tight_layout()
    figure.savefig(OUT / "averages.png", dpi=80)

    rng = np.random.default_rng(7)
    for page, role in enumerate(("main_melody", "sub_melody", "pad", "bass")):
        chosen = [s for s in samples if s.role == role]
        chosen = [chosen[i] for i in rng.choice(len(chosen), size=min(12, len(chosen)), replace=False)]
        figure, axes = plt.subplots(4, 3, figsize=(16, 11))
        for ax, s in zip(axes.flat, chosen):
            t, raw = s.curve(HZ)
            low, high = s.pitches.min() - 1, s.pitches.max() + 1
            for start, end, pitch in zip(s.starts, s.ends, s.pitches):
                ax.plot([start, end], [pitch, pitch], color="#5a7", lw=3, solid_capstyle="butt")
            ax.set_ylim(low, high)
            ax.set_yticks([])
            twin = ax.twinx()
            twin.plot(t, raw, color="#c33", lw=1.2)
            twin.set_ylim(0, 127)
            ax.set_title(f"{s.id[-4:]} {s.family} {s.mood} {s.bpm:.0f}bpm", fontsize=9)
        figure.suptitle(f"MID-FiLD strings, role {role}: notes (green) and CC1 (red, 0..127)")
        figure.tight_layout()
        figure.savefig(OUT / f"samples_{role}.png", dpi=70)
    print(f"\npictures in {OUT}")


if __name__ == "__main__":
    main()
