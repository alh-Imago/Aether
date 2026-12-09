"""What makes an array stall?  python3 -m examples.stall_causes

Random 4x4 grids: each cell gets a few pair rules (two sides join, result goes out chosen sides),
queues are small so they can fill, and values enter from the edges. Every run that ends STALLED is
sorted by root cause. A held value is one that cannot be taken because its side's queue is full
(its cell has a partner side with nothing waiting), or because the cell's own output is stuck.
Root cause of a full queue, looking at the side that would have to supply the partner value:
  edge     the partner side faces the edge of the grid: only the host could supply it
  silent   a neighbour faces that side, but nothing is on its way (no rule sends there, or it had nothing)
  blocked  a neighbour faces that side and it is itself held (the stall came from further on)
  cycle    the blocked chain comes back to the cell it started at
Also: do clashes matter? The same values are put in all at once, or one per tick.
"""
import random
from collections import Counter

from sim import Grid
from sim.grid import PORTS, STEP, OPPOSITE

SIZE = 4


def build(rng, depth, expire=0, cycles=True):
    g = Grid(SIZE, SIZE, depth=depth, expire=expire)
    for x in range(SIZE):
        for y in range(SIZE):
            for _ in range(rng.randint(1, 3)):
                a, b = rng.sample(PORTS, 2)
                outs = tuple(rng.sample(PORTS, rng.randint(1, 2))) if cycles else (
                    tuple(p for p in ("E", "S") if rng.random() < 0.7) or ("E",))
                if not cycles:
                    a, b = ("N", "W") if rng.random() < 0.5 else ("W", "N")
                g.set_rule((x, y), a + b, op="add", k=1, out=outs)
                g.set_rule((x, y), b + a, op="add", k=1, out=outs)
    return g


def feed(g, rng, n, spread):
    plan = []
    for i in range(n):
        side = rng.choice(PORTS)
        j = rng.randrange(SIZE)
        cell = {"N": (j, 0), "S": (j, SIZE - 1), "W": (0, j), "E": (SIZE - 1, j)}[side]
        plan.append((i if spread else 0, cell, side, rng.randrange(1, 99)))
    return plan


def run(g, plan, limit=400):
    for t in range(limit):
        for tt, cell, port, v in plan:
            if tt == t:
                g.inject(cell, port, v)
        g.step()
        if g.deadlocked:
            return True
        if not g.pending and t > max(p[0] for p in plan):
            return False
    return False


def classify(g):
    held = {}
    for (cell, port, _, _), sender in zip(g.pending, g.senders):
        held.setdefault(cell, []).append((port, sender))
    stuck_cells = {c for c, items in held.items() for p, s in items if g._full(c, p)}
    reasons = Counter()
    for cell, items in held.items():
        for port, sender in items:
            if not g._full(cell, port):
                continue
            table = g.rules.get(cell, {})
            partners = {p for key, _ in table if len(key) == 2 and port in key for p in key if p != port}
            kinds = set()
            for p in partners:
                nx, ny = cell[0] + STEP[p][0], cell[1] + STEP[p][1]
                if not (0 <= nx < SIZE and 0 <= ny < SIZE):
                    kinds.add("edge")
                elif (nx, ny) in held:
                    kinds.add("blocked")
                else:
                    kinds.add("silent")
            reasons["blocked" if "blocked" in kinds else "silent" if "silent" in kinds else "edge"] += 1
    # cycle: follow "blocked" neighbours
    cyc = 0
    for cell in held:
        seen, cur = set(), cell
        for _ in range(SIZE * SIZE):
            if cur in seen:
                cyc += cur == cell
                break
            seen.add(cur)
            nxt = None
            for port, _ in held.get(cur, ()):
                for key, _ in g.rules.get(cur, {}):
                    if len(key) == 2 and port in key:
                        p = [q for q in key if q != port][0]
                        n = (cur[0] + STEP[p][0], cur[1] + STEP[p][1])
                        if n in held:
                            nxt = n
            if nxt is None:
                break
            cur = nxt
    if cyc:
        reasons["cycle"] += 1
    return reasons


def main():
    print("runs that stall, out of 300 random grids (depth = queue length, 40 values in)")
    print(f"{'depth':>6}{'spread':>8}{'stalled':>9}   root causes among held values (edge / silent / blocked / grids with a cycle)")
    for depth in (1, 2, 4, 8):
        for spread in (False, True):
            stalls, why = 0, Counter()
            for seed in range(300):
                rng = random.Random(seed)
                g = build(rng, depth)
                if run(g, feed(g, rng, 40, spread)):
                    stalls += 1
                    why.update(classify(g))
            print(f"{depth:>6}{'1/tick' if spread else 'at once':>8}{stalls:>9}   "
                  f"{why['edge']} / {why['silent']} / {why['blocked']} / {why['cycle']}")
    print("\nfeed-forward only (rules send E or S, no loops), same values:")
    for depth in (1, 2, 4):
        stalls, why = 0, Counter()
        for seed in range(300):
            rng = random.Random(seed)
            g = build(rng, depth, cycles=False)
            if run(g, feed(g, rng, 40, False)):
                stalls += 1
                why.update(classify(g))
        print(f"{depth:>6}{'at once':>8}{stalls:>9}   {why['edge']} / {why['silent']} / {why['blocked']} / {why['cycle']}")


def cures():
    print("\nexpiry as a cure (depth 2, 40 values at once): grids that still stall out of 300")
    for expire in (0, 2, 4, 8, 16):
        n = 0
        for seed in range(300):
            rng = random.Random(seed)
            g = build(rng, 2, expire=expire)
            n += run(g, feed(g, rng, 40, False))
        print(f"  expire {expire:>2}: {n}")


if __name__ == "__main__":
    main()
    cures()
