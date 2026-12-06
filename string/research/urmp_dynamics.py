"""How loud URMP's string players play, against the curve the engine draws for the same notes.

    uv run python urmp_dynamics.py        the figures, and a picture in runs/urmp/

A recording says how loud a player was at every moment; the engine, given the score in the time
it was played in (urmp.aligned), draws a curve for the same line. The two are not the same kind
of thing: the engine's curve is what a sample library is to be given, and a library's samples
bring the beginning and the dying of a note themselves, which a recording's loudness has in it.
So what is compared is where the line is strong and weak: over the phrases (both smoothed over
some seconds), and from note to note (each note's own level, with the phrase's taken off).

To compare how far the two move, the engine's curve is read as decibels the way an expression
controller usually works (the level goes with the square of the controller: 40 log10). That is
an assumption: a library may do otherwise (and a modulation controller does more than loudness).

The players of URMP are one to a part: what is seen here speaks of solo playing, not of sections.
"""

from dataclasses import replace

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import urmp
from string_emotizer import measure
from string_emotizer.render import render
from string_emotizer.render.features import FAMILIES

RUNS = urmp.HERE / "runs" / "urmp"
HOP = measure.HOP
PHRASE = 3.0  # seconds over which "the phrase" is smoothed
FLOOR = 30.0  # decibels below a track's loud notes under which a frame counts as that floor (the room, not the player)
CONTRASTS = (0.0, 0.5, 1.0)  # the solo emphasis the engine is asked with


def as_decibels(value) -> np.ndarray:
    """A controller's value (0..1) as the level an expression controller usually gives."""
    return 40 * np.log10(np.clip(value, 1 / 127, 1))


def over_phrases(values: np.ndarray, sounding: np.ndarray) -> np.ndarray:
    """`values` smoothed over PHRASE seconds, counting only the frames where notes sound."""
    width = int(PHRASE / HOP) | 1
    box = np.ones(width)
    weight = np.convolve(sounding.astype(float), box, mode="same")
    return np.convolve(np.where(sounding, values, 0.0), box, mode="same") / np.maximum(weight, 1)


def of_notes(values: np.ndarray, firsts: np.ndarray, lasts: np.ndarray) -> np.ndarray:
    """The mean of `values` in each note (frames firsts[i] .. lasts[i] - 1)."""
    sums = np.concatenate([[0.0], np.cumsum(values)])
    return (sums[lasts] - sums[firsts]) / np.maximum(lasts - firsts, 1)


def related(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.corrcoef(a, b)[0, 1]) if len(a) > 2 and a.std() > 0 and b.std() > 0 else np.nan


def loudest_at(level: np.ndarray) -> float:
    """Where in a note its loudest moment is, 0..1 (the level smoothed over 50 ms)."""
    if len(level) < 9:
        return float(np.argmax(level) / max(len(level), 1))
    return float((np.argmax(np.convolve(level, np.ones(5) / 5, mode="valid")) + 2) / len(level))


def one_track(track: urmp.Played, drawn: dict[float, np.ndarray], velocities: np.ndarray) -> dict:
    """What a recording and the engine's curves for it (by solo emphasis, on the recording's
    frames, 0..1) say. `velocities`: the score's velocity of every played note."""
    rate, samples = measure.read_wav(track.wav)
    loud = measure._loudness(samples, rate)
    count = len(loud)
    firsts = np.clip((track.onsets / HOP).astype(int), 0, count - 1)
    lasts = np.clip(((track.onsets + track.lengths) / HOP).astype(int), firsts + 1, count)
    sounding = np.zeros(count, dtype=bool)
    for first, last in zip(firsts, lasts):
        sounding[first:last] = True
    loud = np.maximum(loud, np.percentile(loud[sounding], 90) - FLOOR)
    power = 10 ** (loud / 10)
    played = 10 * np.log10(np.maximum(of_notes(power, firsts, lasts), 1e-12))  # each note's level
    played_phrase = over_phrases(loud, sounding)
    middles = (firsts + lasts) // 2
    pitch_phrase = over_phrases(np.interp(np.arange(count), middles, track.pitches.astype(float)), sounding)
    found = {"family": track.family, "notes": len(firsts), "seconds": float(sounding.sum() * HOP),
             "played_spread": float(played.std()), "played_phrase_spread": float(played_phrase[sounding].std()),
             "pitch_phrase": related(pitch_phrase[sounding], played_phrase[sounding]),
             "pitch_note": related(track.pitches - pitch_phrase[middles], played - played_phrase[middles])}
    velocity_phrase = over_phrases(np.interp(np.arange(count), middles, velocities), sounding)
    found["velocity_phrase"] = related(velocity_phrase[sounding], played_phrase[sounding])
    found["velocity_note"] = related(velocities - velocity_phrase[middles], played - played_phrase[middles])
    long = np.flatnonzero(track.lengths >= 1.0)
    found["played_peak"] = [loudest_at(loud[firsts[i]:lasts[i]]) for i in long]
    for contrast, curve in drawn.items():
        level = as_decibels(curve[:count])
        phrase = over_phrases(level, sounding)
        notes = of_notes(level, firsts, lasts)
        found[contrast] = {
            "phrase": related(phrase[sounding], played_phrase[sounding]),
            "note": related(notes - phrase[middles], played - played_phrase[middles]),
            "whole": related(notes, played),
            "spread": float(notes.std()), "phrase_spread": float(phrase[sounding].std()),
            "peak": [loudest_at(level[firsts[i]:lasts[i]]) for i in long],
        }
    found["curves"] = (loud, sounding, {contrast: as_decibels(curve[:count]) for contrast, curve in drawn.items()})
    return found


def all_tracks(found) -> list[dict]:
    """one_track for every recording of a string player, each once."""
    said, seen_as = [], {}
    for index, piece, track in urmp.different(found):
        if index not in seen_as:
            seen = urmp.aligned(piece)
            # the whole curve on one controller (E alone): what the engine means, undivided
            tracks = {id: replace(each, use={"E": True, "M": False, "V": False}) if each.on else each for id, each in seen.state.tracks.items()}
            rendered = {contrast: render(seen.doc, replace(seen.state, tracks=tracks, solo_contrast=contrast)) for contrast in CONTRASTS}
            seen_as = {index: (seen, rendered)}
        seen, rendered = seen_as[index]
        frames = (np.arange(int(track.t[-1] / HOP) + 200) + 0.5) * HOP
        drawn = {}
        for contrast in CONTRASTS:
            events = rendered[contrast][seen.ids[track.number]]["E"]
            ticks = np.array([tick for tick, _ in events])
            drawn[contrast] = np.interp(frames, seen.doc.tempo.seconds(ticks) + seen.offset, np.array([value for _, value in events]) / 127)
        # the score's velocity of each played note (of a note without a partner in the score: its neighbours')
        written = urmp._in_order(seen.doc.tracks[track.number - 1].notes)
        pairs = seen.pairs[track.number]
        velocities = np.interp(np.arange(len(track.onsets)), [j for _, j in pairs], [written[i].vel for i, _ in pairs])
        each = one_track(track, drawn, velocities)
        each["name"] = f"{piece.name} #{track.number}"
        said.append(each)
    return said


def report(said: list[dict]) -> None:
    usable = [each for each in said if each["notes"] >= 40]
    mean = lambda values: float(np.nanmean(values))
    print(f"{len(usable)} recordings of string players with 40 notes and more ({sum(each['seconds'] for each in usable) / 60:.0f} minutes of notes)")
    print("\nwhere the line is strong and weak: how the engine's curve goes with the player's loudness")
    print("(the middle of the recordings; 0: not at all, 1: exactly, below 0: the other way round)")
    print(f"  {'':<28}{'over phrases':>14}{'note to note':>14}{'both':>8}")
    for contrast in CONTRASTS:
        print(f"  {'engine, solo emphasis ' + str(contrast):<28}{mean([each[contrast]['phrase'] for each in usable]):>14.2f}"
              f"{mean([each[contrast]['note'] for each in usable]):>14.2f}{mean([each[contrast]['whole'] for each in usable]):>8.2f}")
    print(f"  {'the pitch alone (higher: louder)':<28}{mean([each['pitch_phrase'] for each in usable]):>10.2f}{mean([each['pitch_note'] for each in usable]):>14.2f}")
    print(f"  {'the score file' + chr(39) + 's velocities alone':<28}{mean([each['velocity_phrase'] for each in usable]):>10.2f}{mean([each['velocity_note'] for each in usable]):>14.2f}")
    print("\n  by the instrument (solo emphasis 0)      recordings  over phrases  note to note")
    for family in FAMILIES:
        of_family = [each for each in usable if each["family"] == family]
        if of_family:
            print(f"  {family:<40}{len(of_family):>10}{mean([each[0.0]['phrase'] for each in of_family]):>14.2f}{mean([each[0.0]['note'] for each in of_family]):>14.2f}")
    shares = [np.mean([each[0.0]["phrase"] > 0 for each in usable]), np.mean([each[0.0]["note"] > 0 for each in usable])]
    print(f"  recordings the engine goes with (above 0): over phrases {shares[0] * 100:.0f} of 100, note to note {shares[1] * 100:.0f} of 100")

    print("\nhow far the level moves, in decibels (the middle of the recordings; the engine's read as an expression controller)")
    print(f"  {'':<28}{'from note to note':>18}{'over phrases':>14}")
    print(f"  {'the players':<28}{np.median([each['played_spread'] for each in usable]):>18.1f}{np.median([each['played_phrase_spread'] for each in usable]):>14.1f}")
    for contrast in CONTRASTS:
        print(f"  {'engine, solo emphasis ' + str(contrast):<28}{np.median([each[contrast]['spread'] for each in usable]):>18.1f}"
              f"{np.median([each[contrast]['phrase_spread'] for each in usable]):>14.1f}")

    played = np.concatenate([each["played_peak"] for each in usable])
    drawn = np.concatenate([each[0.0]["peak"] for each in usable])
    thirds = lambda values: " ".join(f"{share * 100:.0f}" for share in np.histogram(values, bins=[0, 1 / 3, 2 / 3, 1.0001])[0] / len(values))
    print(f"\nwhere in a note of a second and more the loudest moment is ({len(played)} notes): of 100, in its first, middle, last third")
    print(f"  the players   {thirds(played)}\n  the engine    {thirds(drawn)}")


def picture(said: list[dict]) -> None:
    RUNS.mkdir(parents=True, exist_ok=True)
    shown = []
    for family in FAMILIES:  # for each instrument the recording with the most notes
        of_family = [each for each in said if each["family"] == family]
        if of_family:
            shown.append(max(of_family, key=lambda each: each["notes"]))
    figure, axes = plt.subplots(len(shown), 1, figsize=(16, 3.2 * len(shown)))
    for ax, each in zip(np.atleast_1d(axes), shown):
        loud, sounding, drawn = each["curves"]
        t = np.arange(len(loud)) * HOP
        inside = t < 60
        middle = np.median(loud[sounding])
        ax.plot(t[inside], np.where(sounding, loud - middle, np.nan)[inside], color="#bbbbbb", linewidth=0.7, label="the player (decibels from the middle)")
        ax.plot(t[inside], np.where(sounding, over_phrases(loud, sounding) - middle, np.nan)[inside], color="#c0504d", linewidth=2, label="... over phrases")
        for contrast, colour in ((0.0, "#4f81bd"), (1.0, "#7f3f98")):
            curve = drawn[contrast]
            ax.plot(t[inside], np.where(sounding, curve - np.median(curve[sounding]), np.nan)[inside], color=colour, linewidth=1.2,
                    label=f"the engine, solo emphasis {contrast}")
        ax.set(title=f"{each['name']} ({each['family']}): the first minute", ylim=(-25, 15), ylabel="decibels")
        ax.legend(loc="lower right", ncols=4, fontsize=8)
    figure.tight_layout()
    figure.savefig(RUNS / "dynamics.png", dpi=110)
    plt.close(figure)
    print(f"\npicture: {RUNS / 'dynamics.png'}")


if __name__ == "__main__":
    said = all_tracks(urmp.pieces())
    report(said)
    picture(said)
