"""The order job with more cells between the join and the decider.

Run from the repo root:  python3 -m examples.longer_reach
"""
from sim.jobs import JOIN, long_link, long_separate, run_order, cells_used

setups = [
    ("history, relays overwrite", lambda n: long_link(n, mark="own")),
    ("history, relays keep", long_link),
    ("no history, separate row", long_separate),
]
for relays in (0, 1, 2, 5, 10):
    print(f"{relays} relay cells")
    for name, build in setups:
        g = build(relays)
        ab = run_order(g, "AB", at=JOIN)
        ticks = g.tick
        ok = ab != run_order(g, "BA", at=JOIN)
        print(f"  {name:28} cells {cells_used(g):3}  ticks {ticks:3}  "
              f"{'tells them apart' if ok else 'CANNOT tell'}")
