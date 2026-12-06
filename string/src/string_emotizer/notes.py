"""Which notes of a track are music at all, whatever instrument plays it.

A MIDI file made in a DAW holds notes that are not to be heard as music: key switches (notes far
outside the instrument's range that tell a sample library which articulation to play), and a
note put at the very beginning of a track to hold its place in time. They stay in the file and
are saved as they came; the program leaves them out of everything it computes, draws as music
and plays.

Two things are looked at here, from the notes alone:

- **Pitches apart from the music.** The pitches a track uses are divided where more than an
  octave lies empty between them. The group that sounds longest is the music; another group is
  music too when it has its share of the time (two registers of one part), and no music when it
  only sounds now and then (key switches are short).
- **A note at the very beginning that holds the place.** It stands alone at the beginning, an
  octave or more below everything that follows, and a rest follows it.

The instrument's own range is a third thing (render/features.py: LOWEST, HIGHEST), looked at
where the instrument is known.
"""

from typing import Sequence

APART = 12  # semitones: more than this, empty, between the pitches a track uses divides them into groups
SMALL = 0.15  # a group apart from the music is no music when it sounds for less than this part of the music's time
AT_START = 1 / 8  # of a quarter note: a note that begins within this of the beginning is "at the beginning"
REST_AFTER = 1.0  # quarter notes of silence after it


def aside(notes: Sequence, ppq: int) -> frozenset[int]:
    """The places (in `notes`) of the notes that are no music. `notes` have tick, dur and pitch."""
    out = {place for place, note in enumerate(notes) if note.dur <= 0}
    live = [place for place in range(len(notes)) if place not in out]
    if len(live) < 2:
        return frozenset(out)

    # Pitches apart from the music.
    pitches = sorted({notes[place].pitch for place in live})
    group_of, groups = {pitches[0]: 0}, 1
    for below, pitch in zip(pitches, pitches[1:]):
        groups += pitch - below > APART
        group_of[pitch] = groups - 1
    sounds = [0] * groups
    for place in live:
        sounds[group_of[notes[place].pitch]] += notes[place].dur
    music = max(range(groups), key=lambda group: sounds[group])
    out |= {place for place in live
            if group_of[notes[place].pitch] != music and sounds[group_of[notes[place].pitch]] < SMALL * sounds[music]}

    # A note at the very beginning that holds the place.
    rest = [place for place in live if place not in out]
    first = [place for place in rest if notes[place].tick < ppq * AT_START]
    later = [place for place in rest if notes[place].tick >= ppq * AT_START]
    if first and later:
        below = max(notes[place].pitch for place in first) <= min(notes[place].pitch for place in later) - 12
        silence = min(notes[place].tick for place in later) - max(notes[place].tick + notes[place].dur for place in first)
        if below and silence >= ppq * REST_AFTER:
            out |= set(first)
    return frozenset(out)
