"""The engine's vibrato rules fitted to what URMP's string players do.

    uv run python urmp_vibrato.py        first: measures (runs/urmp/measured.npz)
    uv run python urmp_fit.py            the rules' numbers that follow the players best, and how much better

The rules are written here once more, for every frame of every note at once and with their
numbers as things that can be moved (the engine's own function goes note by note and its numbers
are fixed); with the engine's numbers this copy must draw what the engine draws, which is checked
first. Then the numbers are moved until the rules' depth, times one factor for the whole
(the rules give a share of the controller's way, the players cents), is nearest to the players'
depth at every frame. A note without a vibrato counts as depth 0, so what the rules are fitted to
is the depth to expect on such a note: a rule draws the same on equal notes, players do not.

Whether the fitted numbers are better and not only fitted to these pieces is asked on pieces left
out of the fitting (five turns, each leaving a fifth of the pieces out). A small network is
given the same notes to learn, to see whether something other than rules would follow better.
"""

import argparse

import numpy as np
import torch

import urmp
import urmp_vibrato
from string_emotizer.render import engine
from string_emotizer.render.features import FAMILIES, LOWEST

OPEN = urmp_vibrato.OPEN
BIASED_END = 0.05  # seconds before a note's end in which the measured depth is too low (a vibrato is followed to its last turning point)

# The rules' numbers as the engine has them (name: value, the least and the most a fit may give).
ENGINE = {
    "none_below": (engine.NO_VIBRATO, 0.15, 0.5), "full_from": (engine.VIBRATO_FULL, 0.4, 1.5), "growth": (1.0, 0.5, 3.0),
    "delay": (engine.VIBRATO_DELAY, 0.0, 0.8), "delay_full": (engine.DELAY_FULL, 0.6, 4.0),
    "rise": (engine.VIBRATO_RISE[0], 0.05, 0.8), "rise_of_length": (engine.VIBRATO_RISE[1], 0.0, 0.8), "rise_most": (9.0, 0.3, 9.0),
    "first": (1 / 3, 0.0, 0.8), "release": (engine.VIBRATO_RELEASE, 0.05, 0.8), "at_end": (engine.VIBRATO_AT_END, 0.0, 1.0),
    "by_level": (engine.VIBRATO_BY_LEVEL[1] / engine.VIBRATO_BY_LEVEL[0], 0.0, 6.0), "register": (engine.VIBRATO_BY_REGISTER, 0.0, 0.6),
    "last": (engine.VIBRATO_LAST_OF_PHRASE, 0.3, 1.2),
    "lowest_open": (0.0, 0.0, 1.0),  # a note on the lowest string played open (the engine draws none there)
    "open_string": (1.0, 0.0, 1.0),  # a note at the pitch of another open string (the engine does not ask)
    "viola": (engine.VIBRATO_BY_FAMILY["viola"], 0.0, 1.5), "cello": (engine.VIBRATO_BY_FAMILY["cello"], 0.0, 1.5),
    "bass": (engine.VIBRATO_BY_FAMILY["bass"], 0.0, 1.5),
    "sub_melody": (float(engine.VIBRATO_BY_ROLE[1]), 0.0, 1.5), "pad": (float(engine.VIBRATO_BY_ROLE[2]), 0.0, 1.5),
    "bass_role": (float(engine.VIBRATO_BY_ROLE[3]), 0.0, 1.5),
    "cents": (30.0, 1.0, 200.0),  # the players' cents for the rules' whole way
}
FIXED = ["pad"]  # (no pad line among the long notes of URMP: nothing to fit it to)


def tensors(m: dict, r: dict) -> tuple[dict, dict]:
    """The notes and the frames as the rules need them."""
    family = np.array(FAMILIES)[m["family"]]
    lowest = np.array([LOWEST[name] for name in family])
    same_track = np.concatenate([[False], (m["piece"][1:] == m["piece"][:-1]) & (m["track"][1:] == m["track"][:-1])])
    last_frame = np.full(len(m["length"]), -1)
    last_frame[m["f_note"]] = np.arange(len(m["f_note"]))  # (the frames of a note follow each other: the last one stays)
    as_tensor = lambda values, kind=torch.float64: torch.as_tensor(np.asarray(values), dtype=kind)
    notes = {
        "length": as_tensor(m["length"]), "level": as_tensor(r["level"]),
        "family": as_tensor(m["family"], torch.long), "role": as_tensor(r["role"], torch.long),
        "register": as_tensor(np.clip((m["pitch"] - lowest - 18) / 18, -1, 1)),
        "last": as_tensor(m["last"], torch.bool),
        "lowest_open": as_tensor([pitch == engine.LOWEST_STRING[name] for pitch, name in zip(m["pitch"], family)], torch.bool),
        "open_string": as_tensor([pitch in OPEN[name][1:] for pitch, name in zip(m["pitch"], family)], torch.bool),
        "joined": as_tensor(same_track & (m["gap"] < engine.JOINED), torch.bool),
        "last_frame": as_tensor(last_frame, torch.long), "piece": as_tensor(m["piece"], torch.long),
    }
    frames = {"note": as_tensor(m["f_note"], torch.long), "since": as_tensor(m["f_since"]), "left": as_tensor(m["f_left"]),
              "depth": as_tensor(m["f_depth"]), "engine": as_tensor(r["f_rule"])}
    return notes, frames


def rule(p: dict, notes: dict, frames: dict) -> torch.Tensor:
    """The rules' depth (0..1) at every frame, with the numbers `p`: engine._vibrato, all notes at once."""
    length, note = notes["length"], frames["note"]
    part = ((length - p["none_below"]) / (p["full_from"] - p["none_below"])).clamp(0, 1)
    grown = torch.where(part > 0, part.clamp(min=1e-9) ** p["growth"], torch.zeros_like(part))
    delay = p["delay"] * ((length - p["none_below"]) / (p["delay_full"] - p["none_below"])).clamp(0, 1)
    rise = (p["rise"] + p["rise_of_length"] * length).clamp(max=p["rise_most"])
    one = torch.ones((), dtype=torch.float64)
    by_family = torch.stack([one, p["viola"], p["cello"], p["bass"]])[notes["family"]]
    by_role = torch.stack([one, p["sub_melody"], p["pad"], p["bass_role"]])[notes["role"]]
    target = (engine.VIBRATO_BY_LEVEL[0] * (1 + p["by_level"] * notes["level"]) * grown * by_role * by_family
              * (1 + p["register"] * notes["register"]) * torch.where(notes["last"], p["last"], one)
              * torch.where(notes["lowest_open"], p["lowest_open"], one) * torch.where(notes["open_string"], p["open_string"], one))

    def drawn(since, left, held, at):
        begins = torch.where(target[at] > 0, torch.minimum(held, target[at] * p["first"]) / target[at].clamp(min=1e-9), 0.0)
        since = since - torch.where(held > 0, delay[at] / 2, delay[at])
        onset = torch.where(since >= 0, p["first"] + (1 - p["first"]) * (since / rise[at]).clamp(0, 1), begins)
        ease = p["at_end"] + (1 - p["at_end"]) * (left / p["release"]).clamp(0, 1)
        return target[at] * onset * ease

    # What a note ends with is carried into a note joined to it; a note whose deepest is too
    # little is not drawn at all. (Both taken from the note as it is without what it was handed
    # itself: the engine goes note by note and knows; it makes a difference on few frames.)
    alone = drawn(frames["since"], frames["left"], torch.zeros_like(frames["since"]), note)
    deepest = torch.zeros_like(length).scatter_reduce(0, note, alone.detach(), "amax", include_self=True)
    is_drawn = deepest >= engine.LEAST_VIBRATO
    has_frames = notes["last_frame"] >= 0
    ends_with = torch.where(has_frames & is_drawn, alone[notes["last_frame"].clamp(min=0)], 0.0)
    held = torch.where(notes["joined"], torch.cat([torch.zeros(1, dtype=torch.float64), ends_with[:-1]]), 0.0)
    return torch.where(is_drawn[note], drawn(frames["since"], frames["left"], held[note], note), 0.0).clamp(0, 1)


def start(pinned: dict | None = None) -> dict:
    """The engine's numbers; those of `pinned` at the values given there."""
    return {name: torch.tensor((pinned or {}).get(name, value), dtype=torch.float64) for name, (value, _, _) in ENGINE.items()}


def how_near(p: dict, notes: dict, frames: dict, inside: torch.Tensor) -> torch.Tensor:
    """The mean squared distance in cents between the rules and the players, on the frames `inside`."""
    return ((p["cents"] * rule(p, notes, frames) - frames["depth"])[inside] ** 2).mean()


def fit(notes: dict, frames: dict, inside: torch.Tensor, steps: int = 1500, pinned: dict | None = None) -> dict:
    """The numbers nearest to the players on the frames `inside`; those of `pinned` stay where they are put."""
    pinned = pinned or {}
    p = start(pinned)
    moved = [value.requires_grad_() for name, value in p.items() if name not in FIXED and name not in pinned]
    optimiser = torch.optim.Adam(moved, lr=0.02)
    for step in range(steps):
        optimiser.zero_grad()
        how_near(p, notes, frames, inside).backward()
        optimiser.step()
        with torch.no_grad():
            for name, value in p.items():
                if name not in pinned:
                    value.clamp_(ENGINE[name][1], ENGINE[name][2])
            p["full_from"].clamp_(min=float(p["none_below"]) + 0.1)
            p["delay_full"].clamp_(min=float(p["none_below"]) + 0.2)
        if step == steps * 2 // 3:
            for group in optimiser.param_groups:
                group["lr"] = 0.005
    return {name: value.detach() for name, value in p.items()}


def follows(drawn: torch.Tensor, frames: dict, notes: dict, inside: torch.Tensor) -> tuple[float, float]:
    """How well a depth follows the players' on the frames `inside`: frame by frame, and note by
    note (the mean depth of each note), as correlations (0: not at all, 1: exactly)."""
    def of_notes(values):
        sums = torch.zeros(len(notes["length"]), dtype=torch.float64).index_add(0, frames["note"][inside], values[inside])
        counts = torch.zeros(len(notes["length"]), dtype=torch.float64).index_add(0, frames["note"][inside], torch.ones(int(inside.sum()), dtype=torch.float64))
        return (sums / counts.clamp(min=1))[counts > 0]
    by_frame = torch.corrcoef(torch.stack([drawn[inside], frames["depth"][inside]]))[0, 1]
    by_note = torch.corrcoef(torch.stack([of_notes(drawn), of_notes(frames["depth"])]))[0, 1]
    return float(by_frame), float(by_note)


def network(notes: dict, frames: dict, m: dict, learn: torch.Tensor, ask: torch.Tensor, usable: torch.Tensor) -> torch.Tensor:
    """A small network taught the mean depth of each note from what a note is, on the notes
    `learn`; returns what it says for the notes `ask`."""
    torch.manual_seed(1)
    family = np.array(FAMILIES)[m["family"]]
    gap_after = np.concatenate([m["gap"][1:], [9.0]])
    step = np.concatenate([[0], np.abs(np.diff(m["pitch"]))]).clip(0, 12) / 12
    columns = [notes["length"].clamp(max=4), notes["length"].clamp(min=0.05).log(), notes["level"], notes["register"],
               notes["last"].double(), notes["joined"].double(), notes["lowest_open"].double(),
               torch.as_tensor([pitch in OPEN[name] for pitch, name in zip(m["pitch"], family)], dtype=torch.float64),
               torch.as_tensor(np.clip(m["gap"], 0, 2)), torch.as_tensor(np.clip(gap_after, 0, 2)), torch.as_tensor(step),
               torch.nn.functional.one_hot(notes["family"], 4).double(), torch.nn.functional.one_hot(notes["role"], 4).double()]
    given = torch.cat([column.reshape(len(notes["length"]), -1) for column in columns], dim=1).float()
    sums = torch.zeros(len(notes["length"]), dtype=torch.float64).index_add(0, frames["note"][usable], frames["depth"][usable])
    counts = torch.zeros(len(notes["length"]), dtype=torch.float64).index_add(0, frames["note"][usable], torch.ones(int(usable.sum()), dtype=torch.float64))
    wanted = (sums / counts.clamp(min=1)).float()
    learn = learn & (counts > 0)
    middle, spread = given[learn].mean(0), given[learn].std(0).clamp(min=1e-6)
    net = torch.nn.Sequential(torch.nn.Linear(given.shape[1], 32), torch.nn.ReLU(), torch.nn.Linear(32, 32), torch.nn.ReLU(), torch.nn.Linear(32, 1))
    optimiser = torch.optim.Adam(net.parameters(), lr=0.003, weight_decay=1e-3)
    for _ in range(600):
        optimiser.zero_grad()
        ((net((given[learn] - middle) / spread).squeeze(1) - wanted[learn]) ** 2).mean().backward()
        optimiser.step()
    with torch.no_grad():
        return net((given[ask] - middle) / spread).squeeze(1).double().clamp(min=0)


def main() -> None:
    parser = argparse.ArgumentParser(description="The engine's vibrato rules fitted to URMP's string players.")
    parser.add_argument("--pin", nargs="*", default=[], metavar="NAME=VALUE", help="numbers that are not fitted but put: growth=1 first=0")
    parser.add_argument("--only", action="store_true", help="only the fit to all pieces, not the asking on pieces left out")
    parser.add_argument("--end", type=float, default=BIASED_END, help="seconds before a note's end that are left out of the fitting")
    args = parser.parse_args()
    pinned = {name: float(value) for name, value in (word.split("=") for word in args.pin)}
    kept = urmp_vibrato.RUNS / "measured.npz"
    if not kept.exists():
        raise SystemExit("run urmp_vibrato.py first: it measures")
    m = dict(np.load(kept))
    r = urmp_vibrato.ruled(urmp.pieces())
    notes, frames = tensors(m, r)
    usable = frames["left"] >= args.end

    with torch.no_grad():
        as_engine = rule(start(), notes, frames)
    apart = (as_engine - frames["engine"]).abs()
    print(f"the rules written here against the engine's own, with the engine's numbers: the same within 0.01 on "
          f"{float((apart < 0.01).double().mean()) * 100:.1f} of 100 frames (furthest apart {float(apart.max()):.2f})")

    whole = fit(notes, frames, usable, steps=3000, pinned=pinned)
    print("\nthe numbers that follow the players best (all pieces)        engine      fitted")
    for name, (value, _, _) in ENGINE.items():
        print(f"  {name:<16}{value:>50.2f}{float(whole[name]):>12.2f}" + ("   (put)" if name in pinned else ""))

    if args.only:
        return
    # On pieces that were left out of the fitting.
    pieces = sorted(set(m["piece"].tolist()))
    turn_of = {piece: index % 5 for index, piece in enumerate(pieces)}
    turns = torch.as_tensor([turn_of[piece] for piece in m["piece"].tolist()])
    fitted, by_net = torch.zeros_like(frames["depth"]), torch.zeros(len(notes["length"]), dtype=torch.float64)
    for turn in range(5):
        out = turns == turn
        out_frames = out[frames["note"]]
        p = fit(notes, frames, usable & ~out_frames, pinned=pinned)
        with torch.no_grad():
            fitted[out_frames] = (p["cents"] * rule(p, notes, frames))[out_frames]
        by_net[out] = network(notes, frames, m, ~out, out, usable)
    print("\nhow well each follows the players on pieces it was not fitted to (0: not at all, 1: exactly)")
    print(f"  {'':<34}{'frame by frame':>16}{'note by note':>14}")
    for label, drawn in (("the engine's numbers", frames["engine"]), ("the fitted numbers", fitted), ("a small network (a depth for a note)", by_net[frames["note"]])):
        by_frame, by_note = follows(drawn, frames, notes, usable)
        print(f"  {label:<38}{by_frame:>12.2f}{by_note:>14.2f}")
    for label, low in (("notes of 0.35 s and more", 0.35), ("notes of 0.65 s and more", 0.65)):
        inside = usable & (notes["length"][frames["note"]] >= low)
        print(f"  {label}: " + ", ".join(f"{name} {follows(drawn, frames, notes, inside)[1]:.2f}" for name, drawn in
                                         (("engine", frames["engine"]), ("fitted", fitted), ("network", by_net[frames["note"]]))))


if __name__ == "__main__":
    main()
