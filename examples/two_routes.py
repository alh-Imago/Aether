"""Show every event for the same value arriving by two routes.

Run from the repo root:  python3 -m examples.two_routes
"""
from sim import Grid

g = Grid(mode="path")
g.set_rule((1, 1), "N", out=("E",))
g.set_rule((1, 1), "W", out=("E",))
g.set_rule((2, 1), "W", "N", op="add", k=1, out=("E",))
g.set_rule((2, 1), "W", "W", op="add", k=100, out=("E",))
g.set_rule((3, 1), "W", out=("E",))  # carry the result off the grid

for port in ("N", "W"):
    g.reset()
    g.inject((1, 1), port, 42)
    g.run()
    print(f"42 enters cell (1,1) from {port}")
    for e in g.events:
        op = f"{e.rule.op} {e.rule.k}" if e.rule else "no rule"
        print(f"  tick {e.tick}  cell {e.cell}  port {e.port}  "
              f"history {e.history}  {e.value} -> {e.result}  ({op})")
