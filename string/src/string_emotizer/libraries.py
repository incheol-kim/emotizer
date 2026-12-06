"""The sample libraries the owner has added, a folder each in <home>/libraries/.

A library's folder holds library.json (its name, whether it was put aside, what was measured),
the probes written for it (probe-violin.mid ...) and the recordings the owner made of them
(probe-violin.wav ...). "generic" is no folder: it is the library that is none in particular.

A library is removed in one of two ways: put aside (its folder stays, with everything measured;
it is listed among the kept ones and can be brought back), or deleted with its folder.
"""

import json
import math
import os
import re
import shutil
import time
from pathlib import Path

from . import measure
from .measure import CannotMeasure, Response
from .project import ATTRS, GENERIC

NOTE = "library.json"
_FORBIDDEN = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_DEVICES = {"con", "prn", "aux", "nul", *(f"com{n}" for n in range(1, 10)), *(f"lpt{n}" for n in range(1, 10))}


class LibraryError(ValueError):
    """What was asked of the libraries cannot be done. `kind`: bad_name, reserved, exists, kept,
    unknown, bad_family, no_recording, not_measured (then `detail` says why, family by family)."""

    def __init__(self, kind: str, name: str = "", detail=None):
        super().__init__(f"{kind}: {name}")
        self.kind = kind
        self.name = name
        self.detail = detail


def _checked(name) -> str:
    """A name that can be a library's and its folder's, or a LibraryError."""
    name = name.strip() if isinstance(name, str) else ""
    if (not name or len(name) > 60 or _FORBIDDEN.search(name) or name[-1] in ". " or set(name) <= {"."}
            or name.split(".")[0].casefold() in _DEVICES):
        raise LibraryError("bad_name", name)
    if name.casefold() == GENERIC:
        raise LibraryError("reserved", name)
    return name


def _all(home: Path) -> list[tuple[Path, dict]]:
    """Every library's folder with its note, in the order of their names."""
    root = Path(home) / "libraries"
    found = []
    for folder in sorted(root.iterdir(), key=lambda path: path.name.casefold()) if root.is_dir() else ():
        try:
            note = json.loads((folder / NOTE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue  # not a library's folder: left alone
        if isinstance(note, dict) and isinstance(note.get("name"), str):
            found.append((folder, note))
    return found


def _find(home: Path, name, kept: bool | None = False) -> tuple[Path, dict]:
    """The folder and the note of the library of that name: one in use (kept False), one put
    aside (True), or either (None). A LibraryError "unknown" when there is none."""
    wanted = name.strip().casefold() if isinstance(name, str) else ""
    for folder, note in _all(home):
        if note["name"].casefold() == wanted and (kept is None or bool(note.get("removed")) == kept):
            return folder, note
    raise LibraryError("unknown", str(name))


def _write(folder: Path, note: dict) -> None:
    """The note written whole (beside it, then put in its place). A library that is gone by now
    is a LibraryError "unknown"."""
    part = folder / (NOTE + ".part")
    try:
        part.write_text(json.dumps(note, ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")
        for attempt in range(6):
            try:  # (on Windows a file somebody is reading at this moment cannot be replaced: tried again)
                os.replace(part, folder / NOTE)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.05)
    except FileNotFoundError as error:
        raise LibraryError("unknown", str(note.get("name", ""))) from error
    finally:
        part.unlink(missing_ok=True)


def _finite(value) -> bool:
    """Whether everything in what a note holds is a number that is one (no NaN, no infinity)."""
    if isinstance(value, dict):
        return all(_finite(inner) for inner in value.values())
    if isinstance(value, (list, tuple)):
        return all(_finite(inner) for inner in value)
    return not isinstance(value, float) or math.isfinite(value)


def _measured(note: dict) -> dict[str, dict]:
    """What a note holds of measurements that can be used: family -> {recording, points, tables}.
    A note somebody damaged holds none (the library is then as one that was not measured)."""
    found = {}
    measured = note.get("measured")
    for family, of in measured.items() if isinstance(measured, dict) else ():
        try:
            tables = of["tables"]
            sound = (family in measure.PITCHES and isinstance(of["recording"], str) and _finite(of["points"]) and set(tables) == set(ATTRS)
                     and all(isinstance(table, list) and len(table) == 128
                             and all(type(value) is int and 0 <= value <= 127 for value in table) for table in tables.values()))
            if sound:
                _said(of["points"], of["recording"])
                found[family] = of
        except (KeyError, TypeError, IndexError, ValueError, AttributeError):
            continue
    return found


def _said(points: dict, recording: str) -> dict:
    """What a measurement found, in the few figures the page shows."""
    e, m, v = points["E"], points["M"], points["V"]
    return {
        "recording": recording,
        "E": {"works": e["works"], "range": round(e["level"][-1] - min(e["level"]), 1)},
        "M": {"works": m["works"], "level": round(m["level"][-1] - m["level"][0], 1),
              "brightness": round(m["brightness"][-1] - m["brightness"][0], 2)},
        "V": {"works": v["works"], "by": v["by"], "depth": round(v["depth"][-1] - v["depth"][0], 1),
              "tremor": round(v["tremor"][-1] - v["tremor"][0], 2)},
    }


def listing(home: Path) -> dict:
    """{"libraries": [{name, folder, measured: {family: figures}}], "kept": [{name, measured: [families]}]}:
    the libraries in use, and those put aside with their data."""
    libraries, kept = [], []
    for folder, note in _all(home):
        measured = _measured(note)
        if note.get("removed"):
            kept.append({"name": note["name"], "measured": sorted(measured)})
        else:
            libraries.append({"name": note["name"], "folder": str(folder),
                              "measured": {family: _said(of["points"], of["recording"]) for family, of in measured.items()}})
    return {"libraries": libraries, "kept": kept}


def add(home: Path, name) -> None:
    """A new library of that name, with nothing measured."""
    name = _checked(name)
    for _, note in _all(home):
        if note["name"].casefold() == name.casefold():
            raise LibraryError("kept" if note.get("removed") else "exists", note["name"])
    folder = Path(home) / "libraries" / name
    if folder.exists():  # a folder of that name that is no library's
        raise LibraryError("exists", name)
    folder.mkdir(parents=True)
    _write(folder, {"name": name, "removed": False, "measured": {}})


def restore(home: Path, name) -> None:
    """A library that was put aside is in use again, with what was measured."""
    folder, note = _find(home, name, kept=True)
    _write(folder, {**note, "removed": False})


def remove(home: Path, name, keep_data: bool) -> None:
    """The library is put aside (`keep_data`: its folder stays and it can be brought back) or
    deleted with its folder. One that was put aside can be deleted too."""
    folder, note = _find(home, name, kept=None)
    if keep_data:
        if note.get("removed"):
            raise LibraryError("unknown", str(name))
        _write(folder, {**note, "removed": True})
    else:
        shutil.rmtree(folder)


def folder_of(home: Path, name) -> Path:
    return _find(home, name)[0]


def write_probe(home: Path, name, family: str, cc: dict[str, int]) -> Path:
    """The probe for a patch of that family, written into the library's folder: the file's path."""
    folder, _ = _find(home, name)
    if family not in measure.PITCHES:
        raise LibraryError("bad_family", str(family))
    path = folder / f"probe-{family}.mid"
    path.write_bytes(measure.probe_midi(family, cc))
    return path


def measure_recordings(home: Path, name) -> dict:
    """Measures every recording of a probe in the library's folder (probe-<family>*.wav; of
    several for a family the newest) and keeps what was found.

    {"measured": [families], "problems": {family: why not}, "missing": [families without a recording]}.
    A LibraryError "no_recording" when there is none, "not_measured" when none could be measured.
    """
    folder, note = _find(home, name)
    measured, problems, missing = _measured(note), {}, []
    done = []
    for family in measure.PITCHES:
        try:
            recordings = sorted((path for path in folder.iterdir()
                                 if path.is_file() and path.name.casefold().startswith(f"probe-{family}") and path.suffix.casefold() == ".wav"),
                                key=lambda path: path.stat().st_mtime)
        except FileNotFoundError as error:  # the library was deleted meanwhile
            raise LibraryError("unknown", note["name"]) from error
        if not recordings:
            missing.append(family)
            continue
        try:
            rate, samples = measure.read_wav(recordings[-1])
            points = measure.measure(samples, rate, family)
        except CannotMeasure as error:
            problems[family] = error.kind
            continue
        except OSError:
            problems[family] = "unreadable"
            continue
        measured[family] = {"recording": recordings[-1].name, "points": points, "tables": measure.tables_of(points)}
        done.append(family)
    if len(missing) == len(measure.PITCHES):
        raise LibraryError("no_recording", note["name"])
    if not done:
        raise LibraryError("not_measured", note["name"], problems)
    # The note as it is now (the library may have been put aside while the recordings were measured).
    _write(folder, {**_find(home, name, kept=None)[1], "measured": measured})
    return {"measured": done, "problems": problems, "missing": missing}


def response(home: Path, name) -> Response | None:
    """How the library of that name answers, for a render; None for "generic", for a library
    that is not there (or was put aside) and for one that was not measured: then the curves are
    written as they are meant."""
    if not isinstance(name, str) or name.strip().casefold() == GENERIC:
        return None
    try:
        _, note = _find(home, name)
    except LibraryError:
        return None
    tables = {family: of["tables"] for family, of in _measured(note).items()}
    return Response(tables) if tables else None
