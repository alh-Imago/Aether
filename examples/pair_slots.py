"""How many pair-link slots does a cell need?

Run from the repo root:  python3 -m examples.pair_slots

One learning cell sees a stream of value pairs. Each pair has its own correct
direction (the sign of first minus second). A join is right when the cell
turns it that way; straight counts as not steered, not as wrong. "route" is the shared route link (no slots); the others keep
a small per-cell table of pair links as a LUT RAM would: slots, tag bits, and
what a clash does (steal the slot, or age the resident). Accuracy is taken over
the second half of the run, after the cell has had time to learn.
"""
import random

from sim.grid import turning
from vm.examples import EXAMPLES
from vm.session import Session

JOINS = 2000
POOLS = (4, 8, 16, 32, 64)


def stream(pairs, hot, rng):
    chosen = []
    for _ in range(JOINS):
        pool = pairs[:4] if hot and rng.random() < 0.75 else pairs
        chosen.append(rng.choice(pool))
    return chosen


def score(slots, tag, policy, traffic):
    """(right when it steered, steered at all), both as % of the joins in the second half."""
    s = Session()
    s.load(EXAMPLES["learning link"])
    g = s.grid
    g.pair_slots, g.pair_tag, g.pair_policy = slots, tag, policy
    s.queue("N1", [a for a, _ in traffic])
    s.queue("W1", [b for _, b in traffic])
    s.run(max_ticks=100000)
    joins = [e for e in g.events if e.link and e.note == "joins"]
    half = joins[len(joins) // 2:]
    ways = [(turning(e.rule, e.result, e.link[1]), 1 if e.first > e.value else -1) for e in half]
    steered = [w for w, _ in ways if w]
    right = sum(w == t for w, t in ways if w)
    return right, len(steered), len(half)


def main():
    configs = [("route (no slots)", 0, 8, "age")]
    for k in (8, 16, 32):
        configs.append((f"{k} slots, 8-bit tag, age", k, 8, "age"))
    configs += [("16 slots, 8-bit tag, steal", 16, 8, "steal"),
                ("16 slots, 4-bit tag, age", 16, 4, "age"),
                ("16 slots, no tag", 16, 0, "age"),
                ("16 slots, whole pair, age", 16, 16, "age"),
                ("unlimited (ideal)", 1024, 16, "age")]
    for hot in (False, True):
        print("\n" + ("traffic: 3 in 4 joins from 4 hot pairs" if hot else "traffic: every pair equally likely"))
        print("each cell: right% when it steered / steered% of all joins   (mean of 6 random pair sets)")
        print(f"{'distinct pairs':<30}" + "".join(f"{p:>10}" for p in POOLS))
        for name, k, tag, policy in configs:
            row = []
            for p in POOLS:
                right = steered = total = 0
                for seed in range(6):
                    rng = random.Random(1000 * p + seed)
                    seen = set()
                    while len(seen) < p:
                        a, b = rng.randint(1, 100), rng.randint(1, 100)
                        if a != b:
                            seen.add((a, b))
                    pairs = sorted(seen)
                    rng.shuffle(pairs)
                    r, st, n = score(k, tag, policy, stream(pairs, hot, rng))
                    right, steered, total = right + r, steered + st, total + n
                row.append(f"{100 * right // max(steered, 1)}/{100 * steered // total}")
            print(f"{name:<30}" + "".join(f"{r:>10}" for r in row))


if __name__ == "__main__":
    main()
