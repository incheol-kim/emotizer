"""Render: the curves of E, M and V for the tracks and attributes that are in use.

`render` decides who is computed with whom (project.groups), has the engine say what it means
for each track (a combined dynamics curve and a vibrato depth), and turns that into controller
events: the combined curve is made as strong as is asked, its notes are begun and ended as the
attack and the release say (envelope.py), and it goes whole to the one of E and M that is in use,
or is divided between them when both are. Whether a lane is then written is not decided here
(project.apply_render).
"""

from typing import Mapping

from ..curves import to_events
from ..midi_io import Document, Event
from ..project import GENERIC, ProjectState, groups, timed
from .analysis import FAMILY
from .split import apply_intensity, split
from .engine import GRID_HZ, intents
from .envelope import shaped
from .style import GENERAL, Style

__all__ = ["GRID_HZ", "render"]


def render(doc: Document, state: ProjectState, report: dict | None = None, *, style: Style = GENERAL,
           responses: Mapping | None = None) -> dict[str, dict[str, list[Event]]]:
    """track id -> attribute -> events, for every track and attribute that is computed.

    `style`: the numbers to draw by (style.py; the owner's own when the state asks for it).
    `responses`: by library name, how a measured library answers (measure.Response). A track's
    curves are written for the track's library; for "generic", and for a library that is not
    among them, as they are meant.
    A `report` that is given is told what was made of the piece, for showing; it changes nothing
    of the result: report["roles"] (for each track the role it was given, as [[tick, role], ...]),
    report["model"] ("general" or "personal"), report["unmeasured"] (the libraries tracks name
    that are not among `responses`).
    """
    doc = timed(doc, state)  # at the tempo that is set: what a note's length is in seconds is drawn by
    dynamics, vibrato = groups(state)
    made = intents(doc, state, dynamics, vibrato, report, style)
    responses = responses or {}
    unmeasured = set()
    rendered = {}
    for track in doc.tracks:
        if track.id not in made:
            continue
        intent = made[track.id]
        of_track = state.tracks[track.id]
        use = of_track.use
        response = responses.get(of_track.library)
        if response is None and of_track.library != GENERIC:
            unmeasured.add(of_track.library)

        def written(attr: str, curve):
            """The events of a curve, as this track's library is to be given it."""
            if response is not None:
                curve = response.through(attr, FAMILY[of_track.instrument], curve)
            return to_events(intent.t, curve, doc.tempo)

        lanes = {}
        if intent.combined is not None:
            drawn = apply_intensity(intent.combined, intent.sounding, state.intensity, around_mean=True)
            # After the strength, so that what the two settings do does not depend on it; before
            # the division, where the large flow stays that of the curve as it was drawn: the
            # opening and the closing of the sound fall to E alone.
            combined = shaped(intent.t, drawn, intent.spans, state.attack, state.release)
            if use["E"] and use["M"]:
                m, e = split(combined, intent.sounding, 1 / GRID_HZ, style.e_reference, style.flow_seconds, flow_of=drawn)
                lanes["E"] = written("E", e)
                lanes["M"] = written("M", m)
            else:  # one control for everything: the same curve whichever it is
                one = "E" if use["E"] else "M"
                lanes[one] = written(one, combined)
        if intent.vibrato is not None:
            depth = apply_intensity(intent.vibrato, intent.sounding, state.vibrato_intensity, around_mean=False)
            lanes["V"] = written("V", depth)
        rendered[track.id] = lanes
    if report is not None:
        report["unmeasured"] = sorted(unmeasured)
    return rendered
