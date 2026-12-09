"""One expiry number for the whole grid, or one per cell?

Run from the repo root:  python3 -m examples.expiry

Two pair cells. Each sees true pairs (a value on N, its partner on the other
side some arrivals later) mixed with orphan values that never get a partner.
An orphan left waiting is joined by the next partner: a wrong join, and the real
pair is lost. Expiry drops a waiting value after E other arrivals at its cell.
Too small and a real value expires before its partner comes; too large and an
orphan is still there to be joined. Cell A's partners come soon (0 to 2 arrivals
later), cell B's late (6 to 10). Results are joins that matched the right pair,
out of 300 true pairs per cell.

With a constant delay of d arrivals the right number is exactly d + 2 (300 of 300), and
it falls away sharply either side; the spread in delay is what hurts a single number.
"""
import random

from sim import Grid

PAIRS = 300
ORPHANS = 0.3
CELLS = {"A": ((0, 0), "NW", (0, 2)), "B": ((1, 0), "NE", (6, 10))}


def traffic(name, seed):
    rng = random.Random(seed)
    cell, pair, (low, high) = CELLS[name]
    first, second = pair
    steps = []
    for _ in range(PAIRS):
        if rng.random() < ORPHANS:
            steps.append((first, rng.randint(101, 200)))
        v = rng.randint(1, 100)
        steps.append((first, v))
        steps += [("S", 1)] * rng.randint(low, high)
        steps.append((second, v))
    return steps


def run(grid_wide, own):
    g = Grid(2, 1, expire=grid_wide)
    for cell, pair, _ in CELLS.values():
        for order in (pair, pair[::-1]):
            g.set_rule(cell, order, op="sub", out="opposite")
        g.set_rule(cell, "S", op="pass", out="opposite")
    g.cell_expire = {CELLS[n][0]: e for n, e in own.items()}
    streams = {n: traffic(n, 5 + i) for i, n in enumerate(CELLS)}
    for t in range(max(map(len, streams.values()))):
        for n, steps in streams.items():
            if t < len(steps):
                port, value = steps[t]
                g.inject(CELLS[n][0], port, value)
        g.step()
    for _ in range(2000):                      # let it settle, or stop if it is stuck
        if not g.pending or g.deadlocked:
            break
        g.step()
    out = {}
    for n, (cell, *_ ) in CELLS.items():
        joins = [e for e in g.events if e.cell == cell and e.note == "joins"]
        held = sum(1 for c, *_ in g.pending if c == cell)
        out[n] = (sum(e.result == 0 for e in joins), sum(e.result != 0 for e in joins), held)
    return out


def main():
    levels = [0] + list(range(1, 33))
    table = {e: run(e, {}) for e in levels}
    print("one number for the whole grid: joins right / wrong joins, out of", PAIRS, "pairs per cell")
    print("(STUCK n = the cell filled up and n values were left held at the end)")
    print(f"{'expire':>7} | {'cell A (late 0-2)':>24} | {'cell B (late 6-10)':>24} | {'both right':>10}")
    def show(r):
        return f"{r[0]:>5} / {r[1]:<5}" + (f" STUCK {r[2]}" if r[2] else "")
    for e in levels:
        a, b = table[e]["A"], table[e]["B"]
        print(f"{('never' if e == 0 else e):>7} | {show(a):<24} | {show(b):<24} | {a[0] + b[0]:>10}")
    wide = max(levels, key=lambda e: table[e]["A"][0] + table[e]["B"][0])
    best_a = max(levels, key=lambda e: table[e]["A"][0])
    best_b = max(levels, key=lambda e: table[e]["B"][0])
    own = run(wide, {"A": best_a, "B": best_b})
    print(f"\nbest single number: {wide} -> {table[wide]['A'][0] + table[wide]['B'][0]} right of {2 * PAIRS}")
    print(f"each cell its own (A={best_a}, B={best_b}) -> {own['A'][0] + own['B'][0]} right of {2 * PAIRS}")


if __name__ == "__main__":
    main()
