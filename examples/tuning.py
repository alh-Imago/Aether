"""How strong must a link be before it steers, and how fast should it fade?

Run from the repo root:  python3 -m examples.tuning

One cell has two learning routes. The main route (N then W) sees pairs whose
direction is set by which value is bigger; every FLIP joins the direction is
reversed (the context changes) and NOISE of the joins go the wrong way. The
other route (E then S) is background traffic, BACKGROUND of all joins, and is
what makes the main link fade. A join is right when the cell turns it the way
the context says. Each cell of the table is "right % when it steered / steered %
of all main joins", averaged over several random runs.
  needed (the steers-at number T) runs down the page, fade (F) across:
  F = 0 never fades, F = n loses 1 strength per n background firings.
"""
import random

from sim import Grid
from sim.grid import turning

JOINS = 1500
FLIP = 60
NOISE = 0.10
BACKGROUND = 0.5
SEEDS = 5
NEEDED = (1, 2, 3, 4, 5, 6, 7)
FADES = (0, 1, 2, 3, 4, 6, 8, 12)


def run(needed, fade, seed):
    rng = random.Random(seed)
    g = Grid(1, 1)
    for pair in ("NW", "WN", "ES", "SE"):
        g.set_rule((0, 0), pair, op="sub", out="opposite", link=needed, fade=fade)
    sign, main = 1, []
    for n in range(JOINS):
        if n and n % FLIP == 0:
            sign = -sign
        if rng.random() < BACKGROUND:
            a, b = rng.sample(range(1, 101), 2)
            g.inject((0, 0), "E", a); g.inject((0, 0), "S", b)
        else:
            a, b = rng.sample(range(1, 101), 2)
            want = sign if rng.random() > NOISE else -sign
            big, small = max(a, b), min(a, b)
            first, second = (big, small) if want > 0 else (small, big)
            g.inject((0, 0), "N", first)
            g.step()
            g.inject((0, 0), "W", second)
            main.append(sign)       # what the context says this join should do
        g.step()
    g.run()
    return g, main


def score(needed, fade):
    right = steered = total = 0
    for seed in range(SEEDS):
        g, context = run(needed, fade, seed)
        joins = [e for e in g.events if e.link and e.note == "joins" and {e.first_port, e.port} == {"N", "W"}]
        for e, ideal in zip(joins, context):
            way = turning(e.rule, e.result, e.link[1])
            total += 1
            if way:
                steered += 1
                right += way == ideal
    return 100 * right // max(steered, 1), 100 * steered // max(total, 1)


def lean_table():
    """How far the lean may run (the lean is held in a few bits): a small range follows a
    changing context quickly, a large one ignores noise better."""
    import sim.grid as grid
    global FLIP, NOISE
    saved = (grid.LEAN_MIN, grid.LEAN_MAX, FLIP, NOISE)
    print("\nlean range (needed 3, fade 0): right % when it steered / steered %")
    for noise in (0.0, 0.10, 0.30):
        print(f"\n{int(noise * 100)}% noise")
        print(f"{'lean range \\ flips every':>26}" + "".join(f"{n:>10}" for n in (10, 20, 60, 200)))
        for limit in (1, 2, 3, 4, 8):
            row = []
            for flip in (10, 20, 60, 200):
                grid.LEAN_MIN, grid.LEAN_MAX, FLIP, NOISE = -limit, limit - 1, flip, noise
                row.append("%d/%d" % score(3, 0))
            print(f"{'-%d to +%d' % (limit, limit - 1):>26}" + "".join(f"{r:>10}" for r in row))
    grid.LEAN_MIN, grid.LEAN_MAX, FLIP, NOISE = saved


def main():
    print(f"context flips every {FLIP} joins, {int(NOISE * 100)}% noise, {int(BACKGROUND * 100)}% background traffic")
    print(f"{'needed \\ fade':>14}" + "".join(f"{f:>9}" for f in FADES))
    for t in NEEDED:
        print(f"{t:>14}" + "".join(f"{'%d/%d' % score(t, f):>9}" for f in FADES))


if __name__ == "__main__":
    main()
    lean_table()
