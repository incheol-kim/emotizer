"""The dynamics model: a small network trained on curves composers drew (string/research/),
kept as string/models/dynamics.onnx with a note of what it was trained on (dynamics.json).

It is given rows of features for a line of notes (features.py) and says, for every row, where
the line's dynamics curve stands between its low and its high (0..1): the shape, not the level.
"""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from .features import FEATURES, FRAME_HZ

MODELS = Path(__file__).resolve().parents[3] / "models"
FILE = MODELS / "dynamics.onnx"
NOTE = MODELS / "dynamics.json"


# Where the model's curve stands when nothing is known of it (a model file without the figures).
_STANDING = {"mean": 0.55, "low": 0.3, "high": 0.8, "drawn_low": 0.12, "drawn_high": 0.95}


def _files(folder: Path | None) -> tuple[Path, Path]:
    """The model file and its note: the general ones, or those in the folder of a model of one's own."""
    return (FILE, NOTE) if folder is None else (Path(folder) / FILE.name, Path(folder) / NOTE.name)


def _note(folder: Path | None = None) -> dict:
    note_file = _files(folder)[1]
    try:
        return _read(note_file, note_file.stat().st_mtime_ns)
    except OSError:
        return {}


@lru_cache(maxsize=4)
def _read(note_file: Path, stamp) -> dict:
    try:
        note = json.loads(note_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return note if isinstance(note, dict) else {}


def standing(folder: Path | None = None) -> dict:
    """Where the model's curve stands where notes sound (its mean, its 5th and 95th of 100) and
    where the curves it learned from stand (drawn_low, drawn_high), measured on the test samples."""
    return {**_STANDING, **_note(folder).get("standing", {})}


def _session(folder: Path | None = None):
    """The model ready to run, or None when it is not there or was made for other features
    (then the stand-in engine renders: the program works without the model, only plainer)."""
    file, note_file = _files(folder)
    try:  # a model that was made anew since it was last read is read again
        stamp = (file.stat().st_mtime_ns, note_file.stat().st_mtime_ns)
    except OSError:
        return None
    return _loaded(file, note_file, stamp)


@lru_cache(maxsize=4)
def _loaded(file: Path, note_file: Path, stamp):
    note = _read(note_file, stamp[1])
    if note.get("features") != list(FEATURES) or note.get("frame_hz") != FRAME_HZ:
        return None
    try:
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.log_severity_level = 3
        return onnxruntime.InferenceSession(str(file), options, providers=["CPUExecutionProvider"])
    except Exception:  # a file that is no model, a runtime that is not there: the stand-in renders
        return None


def forget() -> None:
    """Has the files read anew at the next use (after a model was replaced or made)."""
    _read.cache_clear()
    _loaded.cache_clear()


def available(folder: Path | None = None) -> bool:
    return _session(folder) is not None


def shape(rows: np.ndarray, folder: Path | None = None) -> np.ndarray:
    """For rows of features (frames x FEATURES), the curve's place between low and high, 0..1, a frame each."""
    return shapes([rows], folder)[0]


def shapes(lines: list[np.ndarray], folder: Path | None = None) -> list[np.ndarray]:
    """The same for several lines of one length at once (the tracks of a piece): one run of the
    model for all of them is several times faster than a run for each."""
    if not lines or len(lines[0]) == 0:
        return [np.zeros(0) for _ in lines]
    said = _session(folder).run(None, {"rows": np.stack(lines).astype(np.float32)})[0]
    return [line.astype(float) for line in said]
