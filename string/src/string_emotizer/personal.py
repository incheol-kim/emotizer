"""A style of one's own, learned from the owner's own files.

The files (MIDI with the E, M and V curves the owner drew) are put into <home>/personal/material/.

`learn` reads them and measures the numbers a render draws by (render/style.py): where the
owner's curves stand and how far they move for each role, how lively they are, how M and E are
divided when both were drawn, how deep the vibrato is and how soon it begins. The numbers are
kept in <home>/personal/style.json. Where the files say little about a number, it stays near
the general one.

When there is enough material, a model of one's own can be trained from it as well
(string/research/train_personal.py, started by the page): the general model, taught further on
the owner's curves, kept in <home>/personal/ beside the general one, which stays as it is.

The curves were drawn for the library the owner used: what is learned is the hand and that
library together.
"""

import json
import math
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .meter import bar_starts
from .midi_io import UnsupportedMidi, parse_midi
from .project import ATTRS, default_state, groups, has_own_curve
from .render import model
from .render.analysis import Line, analyse
from .render.engine import DELAY_FULL, JOINED, beat_seconds_at, _vibrato
from .render.features import FEATURES, FRAME_HZ, ROLES, frame_features, liveliness_of
from .render.split import split
from .render.style import GENERAL, Style

NOTE = "style.json"
RESEARCH = Path(__file__).resolve().parents[2] / "research"  # where the training lives (its own environment, with PyTorch)
WINDOW = 20.0  # seconds: the stretch of a curve that is looked at as one (MID-FiLD's samples are about as long)
ENOUGH_MINUTES, ENOUGH_FILES = 60.0, 5  # of curves, in as many files: from here on a model of one's own is trained
LEAST_RANGE = 4 / 127  # a stretch that moves less says nothing about shape
REST_WEIGHT = 0.3  # how much a moment without a note counts when a model learns (as in the general training)
_HZ = 50  # the vibrato is compared with the rules on a grid this fine
_BELIEVED_AFTER = 60.0  # seconds of evidence at which a measured number counts as much as the general one
_LIVELINESS = ((0.12, 0.137), (0.80, 0.30))  # what 90 of 100 of the curves the model learned from lie between
_FLOWS = (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0)  # the widths of M's smoothing that are tried


class PersonalError(ValueError):
    """`kind`: no_material (no file in the folder has a string track with a curve)."""

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail


def folder(home: Path) -> Path:
    return Path(home) / "personal"


def material_folder(home: Path) -> Path:
    """Where the owner's files go (made when it is asked for)."""
    path = folder(home) / "material"
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class Curve:
    """A string track of one of the owner's files with what was drawn for it, FRAME_HZ times a second."""

    file: str
    track: str
    family: str
    line: Line
    roles: np.ndarray  # for each frame its place in ROLES
    sounding: np.ndarray
    rows: np.ndarray  # what the model is told of the line (at the usual liveliness)
    combined: np.ndarray | None  # the dynamics as one curve, 0..1 (M times E over E's usual level when both were drawn)
    e: np.ndarray | None
    m: np.ndarray | None
    v: np.ndarray | None
    v_fine: np.ndarray | None  # the vibrato drawn, and what the general rules would draw, _HZ times a second
    v_rules: np.ndarray | None


def _held(events, tempo, t: np.ndarray) -> np.ndarray | None:
    """A controller's curve at the times `t`, 0..1 (each value held until the next), or None when
    the track has no curve on it."""
    if not has_own_curve(events):
        return None
    seconds = tempo.seconds(np.array([tick for tick, _ in events]))
    values = np.array([value for _, value in events]) / 127
    return values[np.clip(np.searchsorted(seconds, t, side="right") - 1, 0, len(values) - 1)]


def collect(material: Path, cc: dict[str, int]) -> tuple[list[Curve], list[str], list[tuple[str, str]]]:
    """(the curves of every string track that has one, the files read, the files left out with why).
    The roles of a file's tracks are worked out from all its string tracks together, as a render does."""
    material = Path(material)
    files = sorted((path for path in material.rglob("*") if path.is_file() and path.suffix.casefold() in (".mid", ".midi")),
                   key=lambda path: path.relative_to(material).as_posix().casefold()) if material.is_dir() else []
    curves, read, skipped = [], [], []
    for path in files:
        name = path.relative_to(material).as_posix()
        try:
            doc = parse_midi(path.read_bytes())
        except (OSError, UnsupportedMidi) as error:
            skipped.append((name, str(error)))
            continue
        read.append(name)
        state = default_state(doc, cc)
        ids = groups(state)[0]
        if not ids:
            continue
        ctx = analyse(doc, state, ids)
        bars, beat = bar_starts(doc), beat_seconds_at(doc, ctx.t)
        fine = np.arange(0, ctx.length + 1e-9, 1 / _HZ)
        for track in doc.tracks:
            line = ctx.lines.get(track.id)
            if line is None or len(line.starts) == 0:
                continue
            e, m, v = (_held(track.cc.get(cc[a], ()), doc.tempo, ctx.t) for a in ATTRS)
            if e is None and m is None and v is None:
                continue
            rows = frame_features(line.starts, line.ends, line.pitches, family=line.family, role=ctx.roles[track.id],
                                  length=ctx.length, bar_starts=bars, beat_seconds=beat)[1]
            sounding = rows[:, 0] > 0
            combined = m if e is None else e
            if e is not None and m is not None:
                usual = float(np.median(e[sounding])) if sounding.any() else 1.0
                combined = np.clip(m * e / usual, 0, 1) if usual > 0.05 else m
            v_fine = v_rules = None
            if v is not None:
                v_fine = _held(track.cc.get(cc["V"], ()), doc.tempo, fine)
                level = combined if combined is not None else np.full(len(ctx.t), 0.55)
                v_rules = _vibrato(fine, line, ctx, level)
            curves.append(Curve(name, track.name, line.family, line, ctx.roles[track.id], sounding, rows, combined, e, m, v,
                                v_fine, v_rules))
    return curves, read, skipped


def _stretches(frames: int) -> list[tuple[int, int]]:
    """A curve of so many frames as stretches of WINDOW seconds that half overlap (a last one of
    under 8 seconds is left out, unless it is the only one)."""
    width = int(WINDOW * FRAME_HZ)
    found = [(first, min(first + width, frames)) for first in range(0, max(frames - width // 2, 1), width // 2)]
    return [stretch for place, stretch in enumerate(found) if place == 0 or stretch[1] - stretch[0] >= 8 * FRAME_HZ]


def examples(curves: list[Curve]) -> list[tuple[np.ndarray, np.ndarray, np.ndarray, str]]:
    """What a model learns from: (rows, target, weight, file) for every stretch of every curve
    that says something. The target is the stretch between its low and its high; the rows tell
    how lively that stretch is, as in the general training."""
    travel, wide = FEATURES.index("style_travel"), FEATURES.index("style_width")
    made = []
    for curve in curves:
        if curve.combined is None:
            continue
        for first, last in _stretches(len(curve.combined)):
            drawn, on = curve.combined[first:last], curve.sounding[first:last]
            if np.ptp(drawn) < LEAST_RANGE or on.sum() < FRAME_HZ:
                continue
            target = (drawn - drawn.min()) / np.ptp(drawn)
            rows = curve.rows[first:last].copy()
            rows[:, travel], rows[:, wide] = liveliness_of(target, on)
            made.append((rows, target.astype(np.float32), np.where(on, 1.0, REST_WEIGHT).astype(np.float32), curve.file))
    return made


def set_aside(made: list) -> tuple[list, list, list] | None:
    """The examples divided by their files for a training: (learn, watch, judge), each (rows,
    target, weight). Of every five files one is watched while learning (the model's best state
    is chosen by it) and one is kept to judge the result by; a file's stretches all go one way,
    since the tracks of a piece rise and fall together. None with fewer than five files."""
    files = sorted({file for _, _, _, file in made})
    if len(files) < ENOUGH_FILES:
        return None
    watch, judge = set(files[2::5]), set(files[4::5])
    return ([e[:3] for e in made if e[3] not in watch | judge], [e[:3] for e in made if e[3] in watch],
            [e[:3] for e in made if e[3] in judge])


def _towards(general: float, measured: float, seconds: float) -> float:
    """A measured number, as far from the general one as there is evidence for it."""
    weight = seconds / (seconds + _BELIEVED_AFTER)
    return float(general + weight * (measured - general))


def _levels(curves: list[Curve]) -> tuple[list[float], list[float], dict]:
    """By role: where the curves stand and how far they move within a stretch."""
    level, moved, said = list(GENERAL.level), list(GENERAL.range), {}
    for place, role in enumerate(ROLES):
        values, ranges = [], []
        for curve in curves:
            if curve.combined is None:
                continue
            on = curve.sounding & (curve.roles == place)
            if on.sum() >= 4 * FRAME_HZ:
                values.append(curve.combined[on])
            for first, last in _stretches(len(on)):
                if on[first:last].sum() >= 4 * FRAME_HZ:
                    ranges.append(float(np.ptp(curve.combined[first:last][on[first:last]])))
        seconds = sum(len(of_curve) for of_curve in values) / FRAME_HZ
        if values:
            level[place] = _towards(GENERAL.level[place], float(np.concatenate(values).mean()), seconds)
        if ranges:
            moved[place] = _towards(GENERAL.range[place], float(np.mean(ranges)), len(ranges) * WINDOW / 2)
        said[role] = {"seconds": round(seconds, 1), "level": round(float(np.concatenate(values).mean()), 3) if values else None,
                      "range": round(float(np.mean(ranges)), 3) if ranges else None}
    return [round(value, 3) for value in level], [round(value, 3) for value in moved], said


def _liveliness(made: list) -> tuple[float, float]:
    """How lively the owner's curves are, within what the model knows."""
    travel, wide = FEATURES.index("style_travel"), FEATURES.index("style_width")
    if not made:
        return GENERAL.liveliness
    found = np.median([[rows[0, travel], rows[0, wide]] for rows, _, _, _ in made], axis=0)
    seconds = len(made) * WINDOW / 2
    return tuple(round(float(np.clip(_towards(general, measured, seconds), low, high)), 3)
                 for general, measured, low, high in zip(GENERAL.liveliness, found, *_LIVELINESS))


def _division(curves: list[Curve]) -> tuple[float, float, float]:
    """Of the tracks with both E and M: (where E usually stands, how slow M is, the seconds they
    were measured on). How slow: the width of the smoothing that makes the combined curve most
    like the M that was drawn."""
    stands, flows, seconds = [], [], 0.0
    for curve in curves:
        if curve.e is None or curve.m is None or curve.sounding.sum() < 4 * FRAME_HZ:
            continue
        on = curve.sounding
        stands.append(curve.e[on])
        off = [float(np.abs(split(curve.combined, on, 1 / FRAME_HZ, 1.0, flow)[0] - curve.m)[on].mean()) for flow in _FLOWS]
        flows.append(_FLOWS[int(np.argmin(off))])
        seconds += on.sum() / FRAME_HZ
    if not stands:
        return GENERAL.e_reference, GENERAL.flow_seconds, 0.0
    return (float(np.clip(np.median(np.concatenate(stands)), 0.4, 1.0)), float(np.median(flows)), seconds)


def _vibrato_habits(curves: list[Curve]) -> tuple[float, float, int]:
    """Against what the general rules would draw on the same notes: (how many times as deep the
    owner's vibrato is, how many times as long it waits on a long note, the notes measured)."""
    depth_own, depth_rules, wait_own, wait_rules = [], [], [], []
    for curve in curves:
        if curve.v_fine is None:
            continue
        reach = -np.inf
        for start, end in zip(curve.line.starts, curve.line.ends):
            after_rest, reach = start - reach >= JOINED, max(reach, end)
            first, last = int(start * _HZ), min(int(end * _HZ), len(curve.v_fine))
            if end - start < 1.0 or last - first < _HZ // 2:
                continue
            own, rules = curve.v_fine[first:last], curve.v_rules[first:last]
            if rules.max() > 0.05:
                depth_own.append(own.max())
                depth_rules.append(rules.max())
            if end - start >= DELAY_FULL and after_rest and own.max() >= 0.08 and rules.max() >= 0.08:
                wait_own.append(np.argmax(own >= 0.6 * own.max()) / _HZ)
                wait_rules.append(np.argmax(rules >= 0.6 * rules.max()) / _HZ)
    deeper = float(np.clip(np.median(depth_own) / max(np.median(depth_rules), 1e-6), 0.2, 3.0)) if depth_own else 1.0
    longer = float(np.clip(np.median(wait_own) / max(np.median(wait_rules), 1e-6), 0.0, 3.0)) if len(wait_own) >= 5 else 1.0
    return deeper, longer, len(depth_own)


def learn(home: Path, cc: dict[str, int]) -> dict:
    """Reads the material and writes <home>/personal/style.json: the numbers of the owner's style
    ("style"), how much material there was ("material") and whether it is enough for a model of
    one's own ("enough"). A PersonalError when there is nothing to learn from."""
    curves, read, skipped = collect(material_folder(home), cc)
    if not curves:
        raise PersonalError("no_material", f"{len(read)} files read")
    made = examples(curves)
    level, moved, by_role = _levels(curves)
    e_reference, flow, divided_seconds = _division(curves)
    deeper, longer, vibrato_notes = _vibrato_habits(curves)
    with_dynamics = [curve for curve in curves if curve.combined is not None]
    minutes = sum(curve.sounding.sum() for curve in with_dynamics) / FRAME_HZ / 60
    files = len({curve.file for curve in with_dynamics})
    note = {
        "made": time.strftime("%Y-%m-%d %H:%M"),
        "cc": {a: int(cc[a]) for a in ATTRS},
        "material": {
            "files": len(read), "skipped": [list(pair) for pair in skipped], "tracks": len(curves),
            "with_dynamics": len(with_dynamics), "files_with_dynamics": files,
            "with_both": sum(curve.e is not None and curve.m is not None for curve in curves),
            "with_vibrato": sum(curve.v is not None for curve in curves),
            "minutes": round(float(minutes), 1), "examples": len(made),
        },
        "needs": {"minutes": ENOUGH_MINUTES, "files": ENOUGH_FILES},
        "enough": bool(minutes >= ENOUGH_MINUTES and files >= ENOUGH_FILES),
        "style": {
            "level": level, "range": moved, "liveliness": list(_liveliness(made)),
            "e_reference": round(_towards(GENERAL.e_reference, e_reference, divided_seconds), 3),
            "flow_seconds": round(_towards(GENERAL.flow_seconds, flow, divided_seconds), 2),
            "vibrato_depth": round(_towards(1.0, deeper, vibrato_notes * 3.0), 2),
            "vibrato_delay": round(_towards(1.0, longer, vibrato_notes * 3.0), 2),
        },
        "measured": {"by_role": by_role, "e_reference": round(e_reference, 3), "flow_seconds": flow,
                     "vibrato_depth": round(deeper, 2), "vibrato_delay": round(longer, 2), "vibrato_notes": vibrato_notes},
    }
    part = folder(home) / (NOTE + ".part")
    part.write_text(json.dumps(note, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(part, folder(home) / NOTE)
    return note


def _style(said, model_folder: Path | None = None) -> Style | None:
    """The style a note holds, or None when what it holds is none: every number must be one and
    lie where such a number can lie (a file somebody changed by hand must not make a render
    write nonsense, or never end)."""
    def numbers(value, count: int, low: float, high: float) -> tuple | None:
        if not isinstance(value, list) or len(value) != count:
            return None
        if not all(type(v) in (int, float) and math.isfinite(v) and low <= v <= high for v in value):
            return None
        return tuple(float(v) for v in value)

    try:
        level, moved = numbers(said["level"], 4, 0, 1), numbers(said["range"], 4, 0, 1)
        lively = numbers(said["liveliness"], 2, 0, 2)
        rest = numbers([said["e_reference"], said["flow_seconds"], said["vibrato_depth"], said["vibrato_delay"]], 4, 0, 10)
    except (KeyError, TypeError):
        return None
    if None in (level, moved, lively, rest) or not 0.3 <= rest[0] <= 1 or not 0.1 <= rest[1] <= 8 or not 0.1 <= rest[2] <= 4 or rest[3] > 4:
        return None
    return Style(level=level, range=moved, liveliness=lively, e_reference=rest[0], flow_seconds=rest[1],
                 vibrato_depth=rest[2], vibrato_delay=rest[3], model=model_folder)


def _note(home: Path) -> dict | None:
    try:
        note = json.loads((folder(home) / NOTE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return note if isinstance(note, dict) and _style(note.get("style")) is not None else None


def has_style(home: Path) -> bool:
    """Whether a style of one's own was learned (and its file is still one)."""
    return _note(home) is not None


def status(home: Path) -> dict:
    """For the page: the folder the material goes into, what was learned ("rule": the note of
    `learn`, or None), and the model of one's own ("neural": whether there is enough material to
    train one, whether one is ready to render with, and what its training said)."""
    note = _note(home)
    own = folder(home)
    ready = (own / model.FILE.name).is_file() and model.available(own)
    trained = None
    if ready:
        said = model._note(own)
        trained = {key: said.get(key) for key in ("made", "examples", "watched", "judged", "general", "personal")}
    return {"folder": str(material_folder(home)), "rule": note,
            "neural": {"enough": bool(note and note.get("enough")), "ready": bool(ready), "trained": trained,
                       "can_train": can_train()}}


def can_train() -> bool:
    """Whether a model of one's own can be trained here: the general model's weights and the
    training script are there."""
    return (model.MODELS / "dynamics.pt").is_file() and (RESEARCH / "train_personal.py").is_file()


def train_command(home: Path, cc: dict[str, int]) -> list[str] | None:
    """The command that trains a model of one's own (in the research environment, which uv
    makes on first use: PyTorch is fetched then), or None when uv is not found."""
    uv = shutil.which("uv")
    if uv is None:
        return None
    return [uv, "run", "--project", str(RESEARCH), "python", str(RESEARCH / "train_personal.py"),
            "--home", str(home), "--cc", ",".join(f"{a}={int(cc[a])}" for a in ATTRS)]


def style_for(home: Path, kind: str) -> Style:
    """The numbers a render draws by: the general ones ("off", or nothing learned yet), the
    owner's ("rule"), or the owner's with the owner's model ("neural")."""
    note = _note(home) if kind in ("rule", "neural") else None
    if note is None:
        return GENERAL
    return _style(note["style"], folder(home) if kind == "neural" else None)
