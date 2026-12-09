"""The scanner watchdog against stalls.  python3 -m examples.scanner

One scanner visits one cell per tick (a 4x4 grid: a lap is 16 ticks). A cell only shows whether it is
blocked and sets a "took data" bit; the scanner counts strikes. W = laps. Same random 4x4 grids as
stall_causes. For each W: grids stuck at the end that were flagged, healthy grids flagged (false
alarms), and the average tick of the first flag. Fast feed = 40 values at once; slow = one every 3 ticks.
"""
import random

from examples.stall_causes import build, feed


def run(depth, W, slow, seeds=300, limit=400):
    stuck = caught = fine = false = 0
    when = []
    for seed in range(seeds):
        rng = random.Random(seed)
        g = build(rng, depth)
        g.scan, g.watchdog = True, W
        plan = feed(g, rng, 40, slow)
        if slow:
            plan = [(t * 3, c, p, v) for t, c, p, v in plan]
        for t in range(limit):
            for tt, cell, port, v in plan:
                if tt == t:
                    g.inject(cell, port, v)
            g.step()
        flagged = bool(g.errors)
        if g.pending:
            stuck += 1; caught += flagged
            if flagged:
                when.append(g.errors[0][0])
        else:
            fine += 1; false += flagged
    return stuck, caught, fine, false, sum(when) / max(len(when), 1)


def main():
    print(f"{'feed':>5}{'depth':>6}{'W laps':>7}{'stuck':>7}{'flagged':>9}{'healthy':>9}{'false':>7}{'first flag tick':>17}")
    for slow in (False, True):
        for depth in (4, 8):
            for W in (1, 2, 3):
                r = run(depth, W, slow)
                print(f"{'slow' if slow else 'fast':>5}{depth:>6}{W:>7}{r[0]:>7}{r[1]:>9}{r[2]:>9}{r[3]:>7}{r[4]:>17.1f}")


if __name__ == "__main__":
    main()
