"""Early warning for a stall: an in/out count and a watchdog.  python3 -m examples.watchdog

Both are watchers only, they change nothing in the grid.
  count    a cell is flagged when one side's queue holds at least C values and no partner side
           has any (more went in on that side than the other side matched).
  watchdog a cell is flagged when it has had a value held for it, or sits with queued values, and has
           taken no arrival for W ticks.
Compared on the random 4x4 grids of stall_causes: for grids that end STALLED, how many ticks before
the stall is final the first flag appears (negative = flagged only after), and whether the flagged
cells include the real root; for grids that do NOT stall, how many raised a flag (false alarms).
"""
import random
from collections import Counter

from sim import Grid
from sim.grid import PORTS
from examples.stall_causes import build, feed, SIZE


def watch(g, plan, count_at, wait_for, limit=120):
    """Run to the limit even after a stall (the rest of the array may still be working). Returns
    (stuck at the end?, first tick of the count flag, first tick of the watchdog flag, last tick any cell took a value)."""
    first_count = first_dog = None
    quiet = Counter()
    last_move = 0
    before = dict(g.seen)
    for t in range(limit):
        for tt, cell, port, v in plan:
            if tt == t:
                g.inject(cell, port, v)
        g.step()
        if g.seen != before:
            last_move = t
        for cell, queues in g.waiting.items():
            for side, q in queues.items():
                partners = {p for key, _ in g.rules.get(cell, {}) if len(key) == 2 and side in key for p in key if p != side}
                if len(q) >= count_at and partners and not any(p in queues for p in partners) and first_count is None:
                    first_count = t
        held = {a[0] for a in g.pending}      # cells with a value waiting to get in
        for cell in list(quiet):
            if cell not in held:
                del quiet[cell]
        for cell in held:
            if g.seen.get(cell, 0) != before.get(cell, 0):
                quiet[cell] = 0
            else:
                quiet[cell] += 1
                if quiet[cell] >= wait_for and first_dog is None:
                    first_dog = t
        before = dict(g.seen)
    return bool(g.pending), first_count, first_dog, last_move


def main():
    print("depth 4, 40 values at once, 300 random grids, run 120 ticks.")
    print("stuck = values still held at the end. flag = the signal fired at any time.")
    print(f"{'signal':>16}{'stuck':>7}{'caught':>8}{'not stuck':>11}{'false alarm':>13}{'first flag (tick, avg)':>24}")
    for name, count_at, wait_for in (("count C=2", 2, 10**9), ("count C=4", 4, 10**9),
                                      ("watchdog W=2", 10**9, 2), ("watchdog W=5", 10**9, 5), ("watchdog W=10", 10**9, 10)):
        stuck = caught = fine = false = 0
        when = []
        for seed in range(300):
            rng = random.Random(seed)
            g = build(rng, 4)
            plan = feed(g, rng, 40, False)
            bad, fc, fd, last = watch(g, plan, count_at, wait_for)
            flag = fc if count_at < 10**9 else fd
            if bad:
                stuck += 1
                if flag is not None:
                    caught += 1; when.append(flag)
            else:
                fine += 1
                false += flag is not None
        print(f"{name:>16}{stuck:>7}{caught:>8}{fine:>11}{false:>13}{sum(when) / max(len(when), 1):>24.1f}")


if __name__ == "__main__":
    main()
