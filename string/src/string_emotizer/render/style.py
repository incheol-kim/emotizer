"""The numbers a render draws by, gathered so that a person's own can stand in their place.

GENERAL is what the engine learned and was given: the levels and widths composers used for each
role in the curves the model learned from, the usual liveliness, the division between M and E,
the vibrato as the studies have it. A style of one's own (personal.py) is the same list with the
numbers measured on one's own files, and, when there is enough of them, a model of one's own.
"""

from dataclasses import dataclass
from pathlib import Path

from .features import DEFAULT_STYLE
from .split import E_REFERENCE, FLOW_SECONDS


@dataclass(frozen=True)
class Style:
    # By role (main melody, sub melody, pad, bass): where a line stands, and how far its shape
    # moves it. The general ones are the mean level and the mean range of MID-FiLD's string
    # curves of each role, over 127.
    level: tuple[float, float, float, float] = (0.61, 0.56, 0.52, 0.51)
    range: tuple[float, float, float, float] = (0.36, 0.29, 0.14, 0.27)
    liveliness: tuple[float, float] = DEFAULT_STYLE  # what the model is asked for (features.DEFAULT_STYLE)
    e_reference: float = E_REFERENCE  # where E stands when the curve is at its large flow (split.py)
    flow_seconds: float = FLOW_SECONDS  # how slow the large flow is that goes to M
    vibrato_depth: float = 1.0  # the rules' depth is multiplied by this
    vibrato_delay: float = 1.0  # and the time a note's vibrato takes to come (before it begins, and to its whole depth) by this
    model: Path | None = None  # the folder of a model of one's own (dynamics.onnx, dynamics.json); None: the general one


GENERAL = Style()
