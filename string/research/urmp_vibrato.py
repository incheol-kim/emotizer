"""What string players do with their vibrato (URMP), and what the engine's rules do on the same notes.

    uv run python urmp_vibrato.py             the figures, and pictures in runs/urmp/
    uv run python urmp_vibrato.py --again     measures anew (else what was measured is read from runs/urmp/measured.npz)

For every note a string player of URMP played: whether it has a vibrato, how deep (cents either
way), how fast, when it begins, how its depth runs along the note (urmp.vibrato_of), with what the
note is (its length, pitch, the rest before it, how loud it was played). Then the engine is asked
for the same notes, in the time they were played in (urmp.aligned): the role and the level it gives
the line, and the vibrato its rules draw. The tables put the two side by side.

The engine's depth is a share of the controller's way (0..1), a player's is in cents: only how a
depth changes from one kind of note to another can be compared, not the depth itself.
"""

import argparse
from types import SimpleNamespace

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import urmp
from string_emotizer import measure
from string_emotizer.project import groups
from string_emotizer.render import engine
from string_emotizer.render.analysis import Line, analyse
from string_emotizer.render.features import FAMILIES, LOWEST, ROLES, phrases_of
from string_emotizer.render.style import GENERAL

RUNS = urmp.HERE / "runs" / "urmp"
FROM_START = np.arange(0, 2.0001, 0.05)  # seconds into a note at which its depth is kept
TO_END = np.arange(-1.0, 0.0001, 0.05)  # and seconds before its end
BINS = (0.0, 0.2, 0.35, 0.5, 0.65, 1.0, 1.5, 2.5, 99.0)  # note lengths, seconds


OPEN = {"violin": (55, 62, 69, 76), "viola": (48, 55, 62, 69), "cello": (36, 43, 50, 57), "bass": (28, 33, 38, 43)}  # the open strings


def loudness_of(track: urmp.Played) -> tuple[np.ndarray, float]:
    """How loud each note of a track was played, in decibels from the middle of the track's notes;
    and that middle itself (decibels of the recording)."""
    rate, samples = measure.read_wav(track.wav)
    loud = measure._loudness(samples, rate)  # a value every 10 ms
    of_notes = np.full(len(track.onsets), np.nan)
    for i, (onset, length) in enumerate(zip(track.onsets, track.lengths)):
        first, last = int(onset / measure.HOP), int((onset + length) / measure.HOP)
        inside = loud[first:max(last, first + 1)]
        if len(inside):
            of_notes[i] = 10 * np.log10(np.mean(10 ** (inside / 10)))
    middle = float(np.nanmedian(of_notes))
    return of_notes - middle, middle


def measured(found) -> dict[str, np.ndarray]:
    """A row for every note the strings played (a recording that is used in several pieces: once),
    and under f_...: a row for every frame of a note (10 ms): which note it is in (its row), how
    long since the note began and until it ends, and how deep the vibrato is there (cents; 0: none)."""
    rows = {name: [] for name in ("piece", "track", "family", "onset", "length", "pitch", "gap", "last", "loud",
                                  "has", "depth", "rate", "delay", "covered", "from_start", "to_end")}
    frames = {name: [] for name in ("f_note", "f_since", "f_left", "f_depth")}
    for index, piece, track in urmp.different(found):
        ends = track.onsets + track.lengths
        phrase = phrases_of(track.onsets, ends)
        loud, _ = loudness_of(track) if track.wav else (np.full(len(track.onsets), np.nan), 0.0)
        for i in range(len(track.onsets)):
            found_in = urmp.vibrato_of(*urmp.cents_of_note(track, i))
            at, deep = found_in.along
            share = deep / found_in.depth if found_in.has else deep
            rows["piece"].append(index)
            rows["track"].append(track.number)
            rows["family"].append(FAMILIES.index(track.family))
            rows["onset"].append(track.onsets[i])
            rows["length"].append(track.lengths[i])
            rows["pitch"].append(track.pitches[i])
            rows["gap"].append(track.onsets[i] - ends[i - 1] if i else 9.0)
            rows["last"].append(i == len(phrase) - 1 or phrase[i + 1] != phrase[i])
            rows["loud"].append(loud[i])
            rows["has"].append(found_in.has)
            rows["depth"].append(found_in.depth)
            rows["rate"].append(found_in.rate)
            rows["delay"].append(found_in.delay if found_in.has else np.nan)
            rows["covered"].append(found_in.covered)
            # the depth along the note as a share of the note's own depth; 0 where there is no vibrato (yet, or any more)
            inside = lambda grid: np.where((grid >= 0) & (grid <= track.lengths[i]), 1.0, np.nan)
            along = lambda grid: (np.interp(grid, at, share, left=0.0, right=0.0) if found_in.has else np.zeros(len(grid)))
            rows["from_start"].append(along(FROM_START) * inside(FROM_START))
            rows["to_end"].append(along(track.lengths[i] + TO_END) * inside(track.lengths[i] + TO_END))
            first, last = np.searchsorted(track.t, [track.onsets[i], ends[i]])
            since = track.t[first:last] - track.onsets[i]
            frames["f_note"].append(np.full(last - first, len(rows["piece"]) - 1))
            frames["f_since"].append(since)
            frames["f_left"].append(ends[i] - track.t[first:last])
            frames["f_depth"].append(np.interp(since, at, deep, left=0.0, right=0.0) if found_in.has else np.zeros(last - first))
    return {name: np.array(values) for name, values in rows.items()} | {name: np.concatenate(values) for name, values in frames.items()}


def ruled(found) -> dict[str, np.ndarray]:
    """What the engine gives every one of those notes (the same rows): the role and the level of
    its line there, and the vibrato its rules draw on the note as it was played; under f_rule,
    that vibrato on every frame of a note (the same rows as measured()'s frames)."""
    rows = {name: [] for name in ("role", "level", "rule_depth", "rule_delay")}
    frames, seen_as = [], {}
    for index, piece, track in urmp.different(found):
        if index not in seen_as:
            seen = urmp.aligned(piece)
            dynamics, _ = groups(seen.state)
            ctx = analyse(seen.doc, seen.state, dynamics)
            seen_as = {index: (seen, ctx, engine._combined(ctx, seen.doc, GENERAL, 0.0, None))}  # (one piece at a time is kept)
        seen, ctx, levels = seen_as[index]
        id = seen.ids[track.number]
        t = track.t - seen.offset  # the frames of the pitch curve, in the document's time
        starts = track.onsets - seen.offset
        line = Line(id, ctx.lines[id].family, starts, starts + track.lengths, track.pitches, np.full(len(starts), 80))
        drawn = engine._vibrato(t, line, SimpleNamespace(roles=ctx.roles), levels[id])
        begun = np.clip((starts * engine.FRAME_HZ).astype(int), 0, len(ctx.t) - 1)
        middles = np.clip(((starts + track.lengths / 2) * engine.FRAME_HZ).astype(int), 0, len(ctx.t) - 1)
        for i in range(len(starts)):
            # (the frames are counted in the recording's time, as measured() counts them: the same rows)
            first, last = np.searchsorted(track.t, [track.onsets[i], track.onsets[i] + track.lengths[i]])
            inside = drawn[first:last]
            deepest = float(inside.max()) if len(inside) else 0.0
            rows["role"].append(ctx.roles[id][begun[i]])
            rows["level"].append(levels[id][middles[i]])
            rows["rule_depth"].append(deepest)
            rows["rule_delay"].append(float(np.argmax(inside >= deepest / 4)) * 0.01 if deepest >= engine.LEAST_VIBRATO else np.nan)
            frames.append(inside)
    return {name: np.array(values) for name, values in rows.items()} | {"f_rule": np.concatenate(frames)}


def _line(label, *cells):
    print(f"  {label:<22}" + "".join(f"{cell:>12}" for cell in cells))


def report(m: dict, r: dict) -> None:
    length, has, depth = m["length"], m["has"], m["depth"]
    long = length >= 0.65
    scale = depth[long].mean() / r["rule_depth"][long].mean()  # cents for the rules' whole way, on the long notes
    print(f"{len(length)} notes of {len(set(zip(m['piece'], m['track'])))} recordings of string players; {has.sum()} with a vibrato")
    print(f"(the rules' depth is shown in cents as if their whole way were {scale:.0f} cents: the same mean depth on notes of 0.65 s and more)")

    print("\nby the length of the note")
    _line("seconds", "notes", "with vib.", "depth (c)", "mean (c)", "rule (c)", "delay (s)", "rule delay")
    for low, high in zip(BINS[:-1], BINS[1:]):
        inside = (length >= low) & (length < high)
        both = inside & has
        _line(f"{low:.2f} - {high:.2f}", inside.sum(), f"{has[inside].mean():.2f}",
              f"{np.median(depth[both]):.1f}" if both.any() else "-", f"{depth[inside].mean():.1f}",
              f"{scale * r['rule_depth'][inside].mean():.1f}",
              f"{np.median(m['delay'][both]):.2f}" if both.any() else "-",
              f"{np.nanmedian(r['rule_delay'][inside]):.2f}" if np.isfinite(r['rule_delay'][inside]).any() else "-")

    print("\nby the instrument (notes of 0.65 s and more)")
    _line("", "notes", "with vib.", "depth (c)", "to violin", "rule", "rate (Hz)")
    violin = np.median(depth[long & has & (m["family"] == 0)])
    for index, family in enumerate(FAMILIES):
        inside = long & (m["family"] == index)
        both = inside & has
        _line(family, inside.sum(), f"{has[inside].mean():.2f}", f"{np.median(depth[both]):.1f}",
              f"{np.median(depth[both]) / violin:.2f}", f"{engine.VIBRATO_BY_FAMILY[family]:.2f}", f"{np.median(m['rate'][both]):.2f}")

    print("\nwhen it begins, by what is before the note (notes of 0.65 s and more with a vibrato)")
    _line("", "notes", "delay (s)", "quarter", "3 quarters", "rule delay")
    for label, inside in (("joined (< 0.1 s)", m["gap"] < engine.JOINED), ("after a breath", (m["gap"] >= engine.JOINED) & (m["gap"] < 0.3)),
                          ("after a rest", m["gap"] >= 0.3)):
        both = long & has & inside
        quarters = np.percentile(m["delay"][both], [25, 50, 75])
        _line(label, both.sum(), f"{quarters[1]:.2f}", f"{quarters[0]:.2f}", f"{quarters[2]:.2f}", f"{np.nanmedian(r['rule_delay'][both]):.2f}")

    print("\nby the role the engine gives the line (notes of 0.65 s and more)")
    _line("", "notes", "with vib.", "depth (c)", "to melody", "rule")
    melody = np.median(depth[long & has & (r["role"] == 0)])
    for index, role in enumerate(ROLES):
        inside = long & (r["role"] == index)
        both = inside & has
        if both.sum() >= 5:
            _line(role, inside.sum(), f"{has[inside].mean():.2f}", f"{np.median(depth[both]):.1f}",
                  f"{np.median(depth[both]) / melody:.2f}", f"{engine.VIBRATO_BY_ROLE[index]:.2f}")

    print("\nby how loud the note was played, against the track's middle (notes of 0.65 s and more)")
    _line("decibels", "notes", "with vib.", "depth (c)", "mean (c)")
    known = long & np.isfinite(m["loud"])
    edges = np.percentile(m["loud"][known], [0, 20, 40, 60, 80, 100])
    for low, high in zip(edges[:-1], edges[1:]):
        inside = known & (m["loud"] >= low) & (m["loud"] <= high)
        both = inside & has
        _line(f"{low:+.1f} .. {high:+.1f}", inside.sum(), f"{has[inside].mean():.2f}", f"{np.median(depth[both]):.1f}", f"{depth[inside].mean():.1f}")

    print("\nby where on the instrument (notes of 0.65 s and more): semitones above its lowest note")
    _line("", "notes", "with vib.", "depth (c)", "mean (c)")
    above = m["pitch"] - np.array([LOWEST[FAMILIES[index]] for index in m["family"]])
    for low, high in ((0, 9), (9, 18), (18, 27), (27, 60)):
        inside = long & (above >= low) & (above < high)
        both = inside & has
        _line(f"{low} - {high}", inside.sum(), f"{has[inside].mean():.2f}", f"{np.median(depth[both]):.1f}", f"{depth[inside].mean():.1f}")

    print("\nopen strings (notes of 0.65 s and more, without the double bass)")
    family_of = np.array(FAMILIES)[m["family"]]
    lowest_open = np.array([pitch == OPEN[family][0] for pitch, family in zip(m["pitch"], family_of)])
    any_open = np.array([pitch in OPEN[family] for pitch, family in zip(m["pitch"], family_of)])
    for label, inside in (("the lowest string, open", lowest_open), ("another open string's pitch", any_open & ~lowest_open), ("other pitches", ~any_open)):
        inside = inside & long & (m["family"] != 3)
        both = inside & has
        _line(label, inside.sum(), f"{has[inside].mean():.2f}", f"{np.median(depth[both]):.1f}" if both.any() else "-", f"{depth[inside].mean():.1f}")

    print("\nthe last note of a phrase against the others (notes of 0.65 s and more)")
    for label, inside in (("last", m["last"]), ("not last", ~m["last"])):
        both = long & has & inside
        _line(label, (long & inside).sum(), f"{has[long & inside].mean():.2f}", f"{np.median(depth[both]):.1f}", f"{depth[long & inside].mean():.1f}")

    print("\nhow well the rules' vibrato follows the players' (0: not at all, 1: exactly)")
    for label, inside in (("note by note: all", length > 0), ("0.35 s and more", length >= 0.35), ("0.65 s and more", long)):
        _line(label, inside.sum(), f"{np.corrcoef(depth[inside], r['rule_depth'][inside])[0, 1]:.2f}")
    _line("moment by moment", len(m["f_depth"]), f"{np.corrcoef(m['f_depth'], r['f_rule'])[0, 1]:.2f}")


def pictures(m: dict, r: dict) -> None:
    RUNS.mkdir(parents=True, exist_ok=True)
    length, has, depth = m["length"], m["has"], m["depth"]
    long = length >= 0.65
    scale = depth[long].mean() / r["rule_depth"][long].mean()
    figure, axes = plt.subplots(2, 3, figsize=(16, 9))

    middles, shares, means, rules, delays, rule_delays = [], [], [], [], [], []
    edges = np.array([0.1, 0.2, 0.3, 0.4, 0.5, 0.65, 0.8, 1.0, 1.3, 1.7, 2.5, 5.0])
    for low, high in zip(edges[:-1], edges[1:]):
        inside = (length >= low) & (length < high)
        if inside.sum() < 8:
            continue
        middles.append(np.median(length[inside]))
        shares.append(has[inside].mean())
        means.append(depth[inside].mean())
        rules.append(scale * r["rule_depth"][inside].mean())
        delays.append(np.percentile(m["delay"][inside & has], [25, 50, 75]) if (inside & has).sum() >= 5 else [np.nan] * 3)
        rule_delays.append(np.nanmedian(r["rule_delay"][inside]) if np.isfinite(r["rule_delay"][inside]).any() else np.nan)
    delays = np.array(delays)

    ax = axes[0, 0]
    ax.plot(middles, shares, "o-", color="#c0504d")
    ax.set(title="notes with a vibrato, by their length", xlabel="seconds", ylabel="share", xscale="log", ylim=(0, 1))
    for at in (engine.NO_VIBRATO, engine.VIBRATO_FULL):
        ax.axvline(at, color="gray", linestyle=":")
    ax = axes[0, 1]
    ax.plot(middles, means, "o-", color="#c0504d", label="players (mean depth, cents)")
    ax.plot(middles, rules, "s--", color="#4f81bd", label=f"rules (whole way = {scale:.0f} cents)")
    ax.set(title="depth by the length of the note", xlabel="seconds", ylabel="cents either way", xscale="log")
    ax.legend()
    ax = axes[0, 2]
    ax.fill_between(middles, delays[:, 0], delays[:, 2], color="#c0504d", alpha=0.2)
    ax.plot(middles, delays[:, 1], "o-", color="#c0504d", label="players (middle, and the middle half)")
    ax.plot(middles, rule_delays, "s--", color="#4f81bd", label="rules")
    ax.set(title="when the vibrato begins", xlabel="length of the note, seconds", ylabel="seconds into the note", xscale="log")
    ax.legend()

    ax = axes[1, 0]
    for low, high, colour in ((0.65, 1.0, "#f0a35e"), (1.0, 1.5, "#c0504d"), (1.5, 9.0, "#7f3f98")):
        inside = has & (length >= low) & (length < high)
        if inside.sum() >= 8:
            ax.plot(FROM_START, np.nanmean(m["from_start"][inside], axis=0), color=colour, label=f"{low}-{high} s ({inside.sum()})")
    ax.set(title="depth along the note, from its start (share of the note's own)", xlabel="seconds", ylim=(0, 1.3))
    ax.legend()
    ax = axes[1, 1]
    for low, high, colour in ((0.65, 1.0, "#f0a35e"), (1.0, 1.5, "#c0504d"), (1.5, 9.0, "#7f3f98")):
        inside = has & (length >= low) & (length < high)
        if inside.sum() >= 8:
            ax.plot(TO_END, np.nanmean(m["to_end"][inside], axis=0), color=colour, label=f"{low}-{high} s")
    ax.set(title="... and towards its end", xlabel="seconds before the end", ylim=(0, 1.3))
    ax.legend()
    ax = axes[1, 2]
    for index, family in enumerate(FAMILIES):
        inside = long & has & (m["family"] == index)
        ax.hist(depth[inside], bins=np.arange(0, 80, 4), histtype="step", density=True, label=f"{family} ({inside.sum()})")
    ax.set(title="depth of the vibratos on notes of 0.65 s and more", xlabel="cents either way")
    ax.legend()
    figure.tight_layout()
    figure.savefig(RUNS / "vibrato.png", dpi=110)
    plt.close(figure)
    print(f"\npicture: {RUNS / 'vibrato.png'}")


def main() -> None:
    parser = argparse.ArgumentParser(description="The vibrato of URMP's string players against the engine's rules.")
    parser.add_argument("--again", action="store_true", help="measure anew instead of reading runs/urmp/measured.npz")
    args = parser.parse_args()
    found = urmp.pieces()
    kept = RUNS / "measured.npz"
    if kept.exists() and not args.again:
        m = dict(np.load(kept))
    else:
        m = measured(found)
        RUNS.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(kept, **m)
    r = ruled(found)
    report(m, r)
    pictures(m, r)


if __name__ == "__main__":
    main()
