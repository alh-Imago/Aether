"""Fair turn between ports: what does it do to arrival order?  python3 -m examples.port_turn

When values reach one cell in the same tick the simulator has to choose which to take first.
"fixed" always takes N, E, S, W in that order (not fair, but always the same). "rotate" moves the
starting port on one place each time a cell had a tie (fair, but which value goes first now depends
on how many ties the cell has had). 
Test: a 5x5 grid, every cell takes pairs of values from any two sides and subtracts (first minus
second, so order matters) and sends the result on out the opposite sides. Random values come in
from all four edges, several per tick. Compared: how many cell-ticks had a tie, and what share of
the output values (by edge, value) differ from the "fixed" run.
"""
import random
from collections import Counter

from sim import Grid
from sim.grid import PORTS

PAIRS = [a + b for a in PORTS for b in PORTS if a != b]


def build(turn, size=5, when_full="wait", depth=16):
    g = Grid(size, size, depth=depth, when_full=when_full, port_turn=turn)
    for x in range(size):
        for y in range(size):
            for pair in PAIRS:
                g.set_rule((x, y), pair, op="sub", k=0, out="opposite")
    return g


def traffic(seed, size, ticks, rate):
    rng = random.Random(seed)
    plan = []
    for t in range(ticks):
        for _ in range(rate):
            side = rng.choice(PORTS)
            i = rng.randrange(size)
            cell = {"N": (i, 0), "S": (i, size - 1), "W": (0, i), "E": (size - 1, i)}[side]
            plan.append((t, cell, side, rng.randrange(1, 200)))
    return plan


def run(g, plan, ticks):
    by = {}
    for t, cell, port, v in plan:
        by.setdefault(t, []).append((cell, port, v))
    for t in range(ticks + 40):
        for cell, port, v in by.get(t, ()):
            g.inject(cell, port, v)
        g.step()
        if g.deadlocked:
            break
    return Counter((cell, out, v) for _, cell, out, v in g.outputs), g


def one_cell():
    """The same tie again and again at one cell: is the answer repeatable?"""
    print("one cell, N=10 and W=3 arrive together, eight times in a row (first minus second):")
    for turn in ("fixed", "rotate"):
        g = Grid(1, 1, port_turn=turn)
        for pair in PAIRS:
            g.set_rule((0, 0), pair, op="sub", k=0, out="opposite")
        got = []
        for _ in range(8):
            g.inject((0, 0), "N", 10); g.inject((0, 0), "W", 3)
            n = len(g.outputs); g.step(); g.run()
            got.append(g.outputs[n][3] if len(g.outputs) > n else None)
        print(f"  {turn:>7}: {got}")


def main():
    one_cell()
    size, ticks = 5, 60
    print(f"{size}x{size} grid, {ticks} ticks of traffic; differences from the fixed run")
    print(f"{'traffic/tick':>13}{'ties(fixed)':>13}{'ties(rotate)':>14}{'rotate differs':>16}{'stalled?':>10}")
    for rate in (1, 2, 4, 8):
        diff = tf = tr = total = stalled = 0
        for seed in range(10):
            plan = traffic(seed, size, ticks, rate)
            a, ga = run(build("fixed"), plan, ticks)
            b, gb = run(build("rotate"), plan, ticks)
            tf += ga.ties; tr += gb.ties
            n = sum(a.values()) or 1
            diff += sum(((a - b) + (b - a)).values()); total += n + (sum(b.values()) or 1)
            stalled += ga.deadlocked or gb.deadlocked
        print(f"{rate:>13}{tf // 10:>13}{tr // 10:>14}{100 * diff // max(total, 1):>15}%{stalled:>10}")


if __name__ == "__main__":
    main()
