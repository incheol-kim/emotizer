"""Trains the dynamics model: from a line of notes to the shape of its combined dynamics curve,
learned from the CC1 curves composers drew (MID-FiLD's string samples).

    uv run python train_dynamics.py [--name NAME] [--epochs N] [--hidden N]

Writes into runs/dynamics/<name>/: the weights (model.pt), the figures against the baselines
(metrics.json), pictures of test samples with what was drawn and what is predicted, and the
model as the program reads it (dynamics.onnx, checked against the weights).

The target is the curve of a sample between its lowest and highest value (0..1): the model
learns where the music swells and falls, not how loud a sample is, which a composer chose for
reasons the notes do not show.
"""

import argparse
import dataclasses
import json
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
from torch import nn

from midfild import Sample, load
from string_emotizer.render import standin
from string_emotizer.render.features import DEFAULT_STYLE, FEATURES, FRAME_HZ, LOWEST, ROLES, frame_features
from string_emotizer.render.features import liveliness_of as style_of

RUNS = Path(__file__).parent / "runs" / "dynamics"
CROP = 60 * FRAME_HZ  # the longest stretch of a sample in one training batch, in frames
LEAST_RANGE = 4  # a curve that moves by fewer steps than this says nothing about shape
REST_WEIGHT = 0.3  # how much a moment without a note counts in the loss: what is drawn there is not heard

# The dataset's two rare roles, as the nearest of the four the model knows.
ROLE_AS = {"riff": "sub_melody", "accompaniment": "pad"}


# A training sample is also learned slower and faster, and a little higher and lower: the same
# curve belongs to the same music whatever its tempo and key. (stretch of time, semitones)
VARIANTS = ((1.0, 0), (0.87, 2), (1.15, -2), (1.0, 3))


def variant(sample: Sample, stretch: float, semitones: int) -> Sample | None:
    """The sample played `stretch` times as slowly and so many semitones higher, or None when that
    would take a note below the instrument."""
    if stretch == 1.0 and semitones == 0:
        return sample
    music = sample.pitches[sample.pitches >= LOWEST[sample.family]]
    if len(music) == 0 or music.min() + semitones < LOWEST[sample.family]:
        return None
    return dataclasses.replace(
        sample, starts=sample.starts * stretch, ends=sample.ends * stretch, cc_times=sample.cc_times * stretch,
        length=sample.length * stretch, beat=sample.beat * stretch, bpm=sample.bpm / stretch,
        bar_starts=sample.bar_starts * stretch,
        pitches=np.where(sample.pitches >= LOWEST[sample.family], sample.pitches + semitones, sample.pitches))


def example(sample: Sample, style: tuple[float, float] | None = None):
    """(features, target, weight) of one sample, or None when its curve says nothing. The rows
    tell how lively the curve is: as the drawn curve is (style None), or as given."""
    role = ROLE_AS.get(sample.role, sample.role)
    assert role in ROLES
    _, raw = sample.curve(FRAME_HZ)
    if np.ptp(raw) < LEAST_RANGE:
        return None
    target = (raw - raw.min()) / np.ptp(raw)
    sounding = sample.sounding(np.arange(len(raw)) / FRAME_HZ)
    if sounding.sum() < FRAME_HZ:
        return None
    t, rows = frame_features(sample.starts, sample.ends, sample.pitches, family=sample.family, role=role,
                             length=sample.length, bar_starts=sample.bar_starts, beat_seconds=sample.beat,
                             style=style or style_of(target, sounding))
    target = target[:len(t)]
    weight = np.where(rows[:, 0] > 0, 1.0, REST_WEIGHT)
    return rows, target.astype(np.float32), weight.astype(np.float32)


class DynamicsNet(nn.Module):
    """Rows of features in, a value between 0 and 1 for each row out. It reads the line forwards
    and backwards, since how a note is shaped depends on what follows as much as on what was."""

    def __init__(self, inputs: int, hidden: int = 96, layers: int = 2, dropout: float = 0.1):
        super().__init__()
        self.enter = nn.Linear(inputs, hidden)
        self.gru = nn.GRU(hidden, hidden, layers, batch_first=True, bidirectional=True, dropout=dropout)
        self.leave = nn.Sequential(nn.Linear(2 * hidden, hidden), nn.GELU(), nn.Linear(hidden, 1))

    def forward(self, rows: torch.Tensor) -> torch.Tensor:
        flow, _ = self.gru(torch.relu(self.enter(rows)))
        return torch.sigmoid(self.leave(flow)).squeeze(-1)


class Together(nn.Module):
    """Several models as one: the mean of what they say."""

    def __init__(self, members: list[DynamicsNet]):
        super().__init__()
        self.members = nn.ModuleList(members)

    def forward(self, rows: torch.Tensor) -> torch.Tensor:
        return torch.stack([member(rows) for member in self.members]).mean(dim=0)


def batches(examples, size: int, rng: np.random.Generator | None):
    """Batches padded to their longest example: (rows, target, weight), weight 0 on the padding.
    With `rng`: shuffled, and a long example cropped at a random place."""
    order = rng.permutation(len(examples)) if rng is not None else np.arange(len(examples))
    for first in range(0, len(order), size):
        chosen = []
        for i in order[first:first + size]:
            rows, target, weight = examples[i]
            if rng is not None and len(rows) > CROP:
                at = rng.integers(0, len(rows) - CROP)
                rows, target, weight = rows[at:at + CROP], target[at:at + CROP], weight[at:at + CROP]
            chosen.append((rows, target, weight))
        longest = max(len(rows) for rows, _, _ in chosen)
        x = np.zeros((len(chosen), longest, len(FEATURES)), dtype=np.float32)
        y = np.zeros((len(chosen), longest), dtype=np.float32)
        w = np.zeros((len(chosen), longest), dtype=np.float32)
        for place, (rows, target, weight) in enumerate(chosen):
            x[place, :len(rows)], y[place, :len(rows)], w[place, :len(rows)] = rows, target, weight
        yield torch.from_numpy(x), torch.from_numpy(y), torch.from_numpy(w)


def loss_of(predicted, target, weight, together: float = 0.0):
    """How far the curve is off, how far its movement is off (a curve of the right height that
    does not swell where the music swells is no use), and, by `together`, how little it rises and
    falls with the drawn one (which a cautious curve near the middle does not answer for)."""
    level = (weight * (predicted - target).abs()).sum() / weight.sum()
    both = weight[:, 1:] * weight[:, :-1]
    movement = (both * ((predicted[:, 1:] - predicted[:, :-1]) - (target[:, 1:] - target[:, :-1])).abs()).sum() / both.sum()
    loss = level + 4 * movement
    if together:
        total = weight.sum(dim=1, keepdim=True)
        p = predicted - (weight * predicted).sum(dim=1, keepdim=True) / total
        y = target - (weight * target).sum(dim=1, keepdim=True) / total
        correlation = (weight * p * y).sum(dim=1) / torch.sqrt((weight * p * p).sum(dim=1) * (weight * y * y).sum(dim=1) + 1e-8)
        loss = loss + together * (1 - correlation).mean()
    return loss


def scores(predict, examples) -> dict:
    """Over examples: the mean error where notes sound, the mean correlation with what was drawn,
    and how much of the range the prediction uses."""
    errors, correlations, ranges = [], [], []
    for rows, target, _ in examples:
        predicted = predict(rows)
        on = rows[:, 0] > 0
        errors.append(np.abs(predicted[on] - target[on]).mean())
        correlations.append(np.corrcoef(predicted, target)[0, 1] if np.ptp(predicted) > 1e-6 else 0.0)
        ranges.append(np.ptp(predicted[on]))
    return {"error": float(np.mean(errors)), "correlation": float(np.mean(correlations)), "range": float(np.mean(ranges))}


def standin_curve(rows: np.ndarray, sample: Sample) -> np.ndarray:
    """What the program's stand-in engine draws for the sample, between its lowest and highest."""
    t = np.arange(len(rows)) / FRAME_HZ
    spans = np.column_stack([sample.starts, sample.ends])
    spans = spans[np.argsort(spans[:, 0], kind="stable")]
    curve = standin._combined(t, spans, rows[:, 0] > 0, np.ones(len(t)))
    return (curve - curve.min()) / max(np.ptp(curve), 1e-9)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default="trial")
    parser.add_argument("--epochs", type=int, default=36)
    parser.add_argument("--hidden", type=int, default=64)
    parser.add_argument("--layers", type=int, default=2)
    parser.add_argument("--dropout", type=float, default=0.3)
    parser.add_argument("--together", type=float, default=0.0, help="the weight of rising and falling with the drawn curve")
    parser.add_argument("--members", type=int, default=4, help="how many models, each from its own beginning, answer together")
    parser.add_argument("--plain", action="store_true", help="no slower, faster, higher and lower variants of the samples")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    out = RUNS / args.name
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(args.seed)

    samples = load()
    made = [(s, example(s)) for s in samples]
    kept = [(s, e) for s, e in made if e is not None]
    train = [(s, e) for s, e in kept if s.split == "train"]
    test = [(s, e) for s, e in kept if s.split == "test"]
    held = set(rng.choice(len(train), size=len(train) // 10, replace=False).tolist())  # a tenth of the training samples, to watch
    watch = [e for i, (_, e) in enumerate(train) if i in held]
    learn = []
    for i, (sample, plain) in enumerate(train):
        if i in held:
            continue
        learn.append(plain)
        for stretch, semitones in () if args.plain else VARIANTS[1:]:
            changed = variant(sample, stretch, semitones)
            changed = example(changed) if changed is not None else None
            if changed is not None:
                learn.append(changed)
    styles = np.array([[e[0][0, FEATURES.index("style_travel")], e[0][0, FEATURES.index("style_width")]] for _, e in train])
    print(f"{len(samples)} samples, {len(kept)} with a curve that says something: learn {len(learn)} (with variants), "
          f"watch {len(watch)}, test {len(test)}")
    print("how lively the drawn curves are (travel a second, width): quartiles",
          np.round(np.percentile(styles, [25, 50, 60, 75], axis=0), 3).tolist())

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    def train_one(seed: int) -> DynamicsNet:
        """One model, trained from its own beginning; what is kept is its state when the watched samples were answered best."""
        torch.manual_seed(seed)
        order = np.random.default_rng(seed)
        model = DynamicsNet(len(FEATURES), args.hidden, args.layers, args.dropout).to(device)
        optimiser = torch.optim.AdamW(model.parameters(), lr=2e-3, weight_decay=1e-4)
        schedule = torch.optim.lr_scheduler.OneCycleLR(optimiser, max_lr=3e-3, total_steps=args.epochs * (len(learn) // 32 + 1))
        best, best_state, began = np.inf, None, time.time()
        for epoch in range(1, args.epochs + 1):
            model.train()
            total, count = 0.0, 0
            for x, y, w in batches(learn, 32, order):
                x, y, w = x.to(device), y.to(device), w.to(device)
                optimiser.zero_grad()
                loss = loss_of(model(x), y, w, args.together)
                loss.backward()
                nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimiser.step()
                schedule.step()
                total, count = total + loss.item(), count + 1
            model.eval()
            with torch.no_grad():
                watched = float(np.mean([loss_of(model(x.to(device)), y.to(device), w.to(device)).item()
                                         for x, y, w in batches(watch, 64, None)]))
            if watched < best:
                best, best_state = watched, {k: v.clone() for k, v in model.state_dict().items()}
            if epoch % 6 == 0 or epoch == 1:
                print(f"seed {seed}  epoch {epoch:3d}  learn {total / count:.4f}  watch {watched:.4f}  best {best:.4f}  "
                      f"{time.time() - began:.0f}s", flush=True)
        model.load_state_dict(best_state)
        return model

    # Several models that began differently answer together (their mean): what one of them
    # happened to learn of a few samples is evened out by the others.
    model = Together([train_one(args.seed + member) for member in range(args.members)]).to(device)
    print(f"parameters: {sum(p.numel() for p in model.parameters()):,} in {args.members} model(s), on {device}")

    def predict(rows: np.ndarray) -> np.ndarray:
        model.eval()
        with torch.no_grad():
            return model(torch.from_numpy(rows)[None].to(device))[0].cpu().numpy()

    torch.save({"states": [member.state_dict() for member in model.members], "features": list(FEATURES),
                "hidden": args.hidden, "layers": args.layers}, out / "model.pt")

    test_examples = [e for _, e in test]
    usual = [example(s, DEFAULT_STYLE) for s, _ in test]  # the same samples, asked for the usual liveliness
    place = np.linspace(0, 1, 50)
    mean_shape = np.mean([np.interp(place, np.linspace(0, 1, len(t)), t) for _, t, _ in learn], axis=0)
    standin_of = {id(e): standin_curve(e[0], s) for s, e in test}
    results = {
        "model, told how lively each drawn curve is": scores(predict, test_examples),
        "model, asked for the usual liveliness": scores(predict, usual),
        "flat line": scores(lambda rows: np.full(len(rows), 0.5), test_examples),
        "mean shape over a sample": scores(lambda rows: np.interp(np.linspace(0, 1, len(rows)), place, mean_shape), test_examples),
        "stand-in engine": {k: float(np.mean([scores(lambda rows, e=e: standin_of[id(e)], [e])[k] for e in test_examples]))
                            for k in ("error", "correlation", "range")},
    }
    by_role = {}
    for role in ("main_melody", "sub_melody", "pad", "bass"):
        of_role = [e for s, e in test if ROLE_AS.get(s.role, s.role) == role]
        if of_role:
            by_role[role] = {"samples": len(of_role), **scores(predict, of_role)}
    results["model by role (told how lively)"] = by_role
    # Where the prediction stands and how wide, against the drawn curves: the engine sets the
    # model's curve to the drawn curves' width with these (a model answers for many hands at once
    # and so moves less than any one of them).
    said = np.concatenate([predict(rows)[rows[:, 0] > 0] for rows, _, _ in usual])
    drawn = np.concatenate([target[rows[:, 0] > 0] for rows, target, _ in usual])
    standing = {"mean": round(float(said.mean()), 3), "low": round(float(np.percentile(said, 5)), 3),
                "high": round(float(np.percentile(said, 95)), 3),
                "drawn_low": round(float(np.percentile(drawn, 5)), 3), "drawn_high": round(float(np.percentile(drawn, 95)), 3)}
    results["the prediction at the usual liveliness, where notes sound: mean, 5th and 95th of 100"] = [
        standing["mean"], standing["low"], standing["high"]]
    results["liveliness of the training curves (travel, width) at 25, 50, 60, 75 of 100"] = np.round(
        np.percentile(styles, [25, 50, 60, 75], axis=0), 3).tolist()
    (out / "metrics.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))

    figure, axes = plt.subplots(4, 3, figsize=(16, 11))
    chosen = rng.choice(len(test), size=12, replace=False)
    for ax, i in zip(axes.flat, chosen):
        sample, (rows, target, _) = test[i]
        t = np.arange(len(rows)) / FRAME_HZ
        for start, end, pitch in zip(sample.starts, sample.ends, sample.pitches):
            ax.plot([start, end], [pitch, pitch], color="#9c9", lw=3, solid_capstyle="butt")
        ax.set_yticks([])
        twin = ax.twinx()
        twin.plot(t, target, color="#c33", lw=1.2, label="drawn")
        twin.plot(t, predict(rows), color="#24c", lw=1.2, label="model, told how lively")
        twin.plot(t, predict(usual[i][0]), color="#2a2", lw=1.0, label="model, usual liveliness")
        twin.plot(t, standin_of[id(test[i][1])], color="#bbb", lw=0.7, label="stand-in")
        twin.set_ylim(-0.05, 1.05)
        ax.set_title(f"{sample.id[-4:]} {sample.family} {sample.role} {sample.mood} {sample.bpm:.0f}bpm", fontsize=9)
    axes.flat[0].figure.legend(*twin.get_legend_handles_labels(), loc="upper right")
    figure.tight_layout()
    figure.savefig(out / "test_samples.png", dpi=70)

    # The model as the program reads it, and a check that the file says what the weights say.
    import onnxruntime

    model.eval()
    rows = test_examples[0][0]
    torch.onnx.export(model.cpu(), (torch.from_numpy(rows)[None],), out / "dynamics.onnx", input_names=["rows"],
                      output_names=["curve"], dynamic_axes={"rows": {0: "lines", 1: "frames"}, "curve": {0: "lines", 1: "frames"}},
                      opset_version=17, dynamo=False)
    session = onnxruntime.InferenceSession(str(out / "dynamics.onnx"), providers=["CPUExecutionProvider"])
    device = torch.device("cpu")  # predict() now asks the model where the export left it
    longer = test_examples[1][0]
    for check in (rows, longer):
        from_file = session.run(None, {"rows": check[None]})[0][0]
        assert np.abs(from_file - predict(check)).max() < 1e-4, "the exported model does not say what the weights say"
    note = {
        "features": list(FEATURES), "frame_hz": FRAME_HZ,
        "what": "the shape of a string line's combined dynamics curve (0..1 between its low and high), a frame each",
        "trained on": "MID-FiLD's string samples (Ryu et al., AAAI 2024; github.com/pozalabs/MID-FiLD; MIT)",
        "trained by": f"string/research/train_dynamics.py --epochs {args.epochs} --hidden {args.hidden} --layers {args.layers} "
                      f"--dropout {args.dropout} --together {args.together} --members {args.members}"
                      f"{' --plain' if args.plain else ''} --seed {args.seed}",
        "standing": standing,
        "scores on the 220 test samples (error: mean distance where notes sound; correlation with the drawn curve)": results,
    }
    (out / "dynamics.json").write_text(json.dumps(note, indent=1), encoding="utf-8")
    print(f"written: {out}")


if __name__ == "__main__":
    main()
