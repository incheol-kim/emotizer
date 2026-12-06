"""Teaches the general dynamics model the owner's own curves: a model of one's own.

    uv run python train_personal.py --home <the program's user folder> [--cc E=11,M=1,V=21] [--epochs 14]

The material is what the program's "style learn" reads (<home>/personal/material/, MIDI files with
the curves the owner drew; string_emotizer/personal.py makes the examples). The general model's
weights (string/models/dynamics.pt) are taken as the beginning and taught further, gently and
held near where they were. Of every five files one is watched and one is kept to judge by;
neither is learned from. After every round the model is asked for the watched files, and what
is kept is each member's state when it answered them best, which may be the state it began with.

Only when the result answers the files kept to judge by (which had no part in choosing it)
better than the general model does is it written: <home>/personal/dynamics.onnx and
dynamics.json. The general model is never changed.

The page starts this and reads its lines: "PROGRESS member members epoch epochs" and, last,
"RESULT {json}". It ends with 0 (a model was written), 3 (the material did not make a better
model: nothing written) or 2 (it could not be done; the RESULT says why).
"""

import argparse
import json
import os
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import torch
from torch import nn

from string_emotizer import personal
from string_emotizer.project import ATTRS, DEFAULT_CC
from string_emotizer.render.features import FEATURES, FRAME_HZ
from train_dynamics import DynamicsNet, Together, batches, loss_of, scores

BASE = Path(__file__).resolve().parents[1] / "models" / "dynamics.pt"
HELD_NEAR = 0.01  # how strongly the weights are held near the general model's
BETTER_BY = 0.002  # the error on the files kept to judge by must fall by this much for the model to be kept


def end(code: int, **result) -> None:
    """Says the result and ends. On Windows the process is ended at once, without the usual
    taking down: after the graphics card's routines for this kind of network were used (PyTorch
    2.14, CUDA 13.0), a process that ends the usual way falls over while it is taken down, after
    everything was written, and whoever started it is told of a crash."""
    print("RESULT " + json.dumps(result), flush=True)
    sys.stderr.flush()
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        kernel32.TerminateProcess(kernel32.GetCurrentProcess(), code)
    sys.exit(code)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", required=True)
    parser.add_argument("--cc", default="")
    parser.add_argument("--epochs", type=int, default=14)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    home = Path(args.home)
    cc = dict(DEFAULT_CC)
    for part in filter(None, args.cc.split(",")):
        attribute, _, number = part.partition("=")
        cc[attribute.strip().upper()] = int(number)
    assert set(cc) == set(ATTRS)

    if not BASE.is_file():
        end(2, why="no_base", detail=str(BASE))
    base = torch.load(BASE, map_location="cpu", weights_only=True)
    if base["features"] != list(FEATURES):
        end(2, why="other_features")

    curves, read, _ = personal.collect(personal.material_folder(home), cc)
    examples = personal.examples(curves)
    divided = personal.set_aside(examples)
    if divided is None or len(divided[0]) < 8 or len(divided[1]) < 4 or len(divided[2]) < 4:
        end(2, why="too_little", examples=len(examples))
    learn, watch, judge = divided
    print(f"{len(read)} files, {len(curves)} tracks with curves, {len(examples)} stretches: learn {len(learn)}, "
          f"watch {len(watch)}, judge {len(judge)}", flush=True)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    def watched(model) -> float:
        model.eval()
        with torch.no_grad():
            return float(np.mean([loss_of(model(x.to(device)), y.to(device), w.to(device)).item()
                                  for x, y, w in batches(watch, 64, None)]))

    members = []
    for place, state in enumerate(base["states"]):
        torch.manual_seed(args.seed + place)
        order = np.random.default_rng(args.seed + place)
        model = DynamicsNet(len(FEATURES), base["hidden"], base["layers"], dropout=0.3).to(device)
        model.load_state_dict(state)
        began_with = [parameter.detach().clone() for parameter in model.parameters()]
        optimiser = torch.optim.AdamW(model.parameters(), lr=3e-4, weight_decay=0.0)
        best, best_state = watched(model), {k: v.clone() for k, v in model.state_dict().items()}
        for epoch in range(1, args.epochs + 1):
            model.train()
            for x, y, w in batches(learn, 16, order):
                x, y, w = x.to(device), y.to(device), w.to(device)
                optimiser.zero_grad()
                loss = loss_of(model(x), y, w)
                loss = loss + HELD_NEAR * sum(((now - then) ** 2).sum() for now, then in zip(model.parameters(), began_with))
                loss.backward()
                nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimiser.step()
            now = watched(model)
            if now < best:
                best, best_state = now, {k: v.clone() for k, v in model.state_dict().items()}
            print(f"PROGRESS {place + 1} {len(base['states'])} {epoch} {args.epochs}", flush=True)
        model.load_state_dict(best_state)
        members.append(model)

    def answers(models):
        together = Together(models).to(device).eval()

        def predict(rows: np.ndarray) -> np.ndarray:
            with torch.no_grad():
                return together(torch.from_numpy(rows)[None].to(device))[0].cpu().numpy()
        return together, predict

    general_members = []
    for state in base["states"]:
        model = DynamicsNet(len(FEATURES), base["hidden"], base["layers"], dropout=0.3)
        model.load_state_dict(state)
        general_members.append(model)
    _, general = answers(general_members)
    own, predict = answers(members)
    of_general, of_own = scores(general, judge), scores(predict, judge)
    figures = {"examples": len(learn), "watched": len(watch), "judged": len(judge), "files": len(read),
               "general": {k: round(v, 4) for k, v in of_general.items()}, "personal": {k: round(v, 4) for k, v in of_own.items()}}
    if of_own["error"] > of_general["error"] - BETTER_BY:
        end(3, why="not_better", **figures)

    # Where the model's curve stands when it is asked for the owner's usual liveliness, against
    # what the owner drew: the engine widens the curve by these (render/engine.shape_gain).
    lively = personal.style_for(home, "rule").liveliness
    travel, wide = FEATURES.index("style_travel"), FEATURES.index("style_width")
    said, drawn = [], []
    for rows, target, _ in judge:
        usual = rows.copy()
        usual[:, travel], usual[:, wide] = lively
        on = rows[:, 0] > 0
        said.append(predict(usual)[on])
        drawn.append(target[on])
    said, drawn = np.concatenate(said), np.concatenate(drawn)
    standing = {"mean": round(float(said.mean()), 3), "low": round(float(np.percentile(said, 5)), 3),
                "high": round(float(np.percentile(said, 95)), 3),
                "drawn_low": round(float(np.percentile(drawn, 5)), 3), "drawn_high": round(float(np.percentile(drawn, 95)), 3)}

    import onnxruntime

    out = personal.folder(home)
    rows = judge[0][0]
    part = out / f"dynamics.onnx.{os.getpid()}.part"  # (a name of its own: a second training must not write into this one's file)
    with warnings.catch_warnings():  # the exporter's remarks on itself are not for the owner's eyes
        warnings.simplefilter("ignore")
        torch.onnx.export(own.cpu(), (torch.from_numpy(rows)[None],), part, input_names=["rows"], output_names=["curve"],
                          dynamic_axes={"rows": {0: "lines", 1: "frames"}, "curve": {0: "lines", 1: "frames"}},
                          opset_version=17, dynamo=False)
    device = torch.device("cpu")  # predict() now asks the model where the export left it
    session = onnxruntime.InferenceSession(str(part), providers=["CPUExecutionProvider"])
    from_file = session.run(None, {"rows": rows[None]})[0][0]
    del session
    if np.abs(from_file - predict(rows)).max() >= 1e-4:
        part.unlink(missing_ok=True)
        end(2, why="export", **figures)
    note = {
        "features": list(FEATURES), "frame_hz": FRAME_HZ,
        "what": "the general dynamics model, taught further on the owner's own curves",
        "made": time.strftime("%Y-%m-%d %H:%M"), "standing": standing, **figures,
    }
    note_part = out / f"dynamics.json.{os.getpid()}.part"
    note_part.write_text(json.dumps(note, indent=1), encoding="utf-8")
    os.replace(part, out / "dynamics.onnx")
    os.replace(note_part, out / "dynamics.json")
    end(0, why="made", **figures)


if __name__ == "__main__":
    main()
