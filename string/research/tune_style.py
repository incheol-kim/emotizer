"""How the model's scores on the test samples change with the liveliness it is asked for:
a table over (travel, width), to see where the usual value should stand.

    uv run python tune_style.py <run>
"""

import sys
from pathlib import Path

import numpy as np
import torch

from midfild import load
from train_dynamics import RUNS, DynamicsNet, Together, example, scores
from string_emotizer.render.features import FEATURES

run = RUNS / sys.argv[1]
saved = torch.load(run / "model.pt", map_location="cpu")
members = []
for state in saved["states"]:
    member = DynamicsNet(len(FEATURES), saved["hidden"], saved["layers"])
    member.load_state_dict(state)
    members.append(member)
model = Together(members)
model.eval()


def predict(rows):
    with torch.no_grad():
        return model(torch.from_numpy(rows)[None])[0].numpy()


test = [s for s in load() if s.split == "test"]
print("travel \ width   " + "   ".join(f"{w:5.3f}      " for w in (0.19, 0.22, 0.235, 0.25, 0.28)))
for travel in (0.24, 0.30, 0.34, 0.39, 0.45, 0.52):
    cells = []
    for width in (0.19, 0.22, 0.235, 0.25, 0.28):
        examples = [e for e in (example(s, (travel, width)) for s in test) if e is not None]
        found = scores(predict, examples)
        cells.append(f"{found['error']:.3f}/{found['correlation']:.3f}")
    print(f"  {travel:4.2f}          " + "  ".join(cells))
