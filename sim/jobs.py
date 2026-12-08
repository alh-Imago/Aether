"""Layouts for the order job, shared by tests and examples.

Two sources reach cell B (1,1): A from the north, B from the west. Both send
the same value. Cell C (2,1) has to answer differently for A-then-B and
B-then-A. C adds its held byte to the value, then notes who just arrived
(10 for A, 20 for B).
"""
from .grid import Grid

FROM = {"A": "N", "B": "W"}


def shared_link(mode):
    """A and B share one link from B (1,1) into C."""
    g = Grid(mode=mode)
    for port in FROM.values():
        g.set_rule((1, 1), port, out=("E",))
    if mode == "path":
        g.set_rule((2, 1), "W", "N", op="add", k="held", store=10, out=("E",))
        g.set_rule((2, 1), "W", "W", op="add", k="held", store=20, out=("E",))
    else:
        # C cannot tell them apart, so it has only one rule.
        g.set_rule((2, 1), "W", op="add", k="held", store=10, out=("E",))
    g.set_rule((3, 1), "W", out=("E",))
    return g


def separate_links():
    """No history: keep B's traffic apart by sending it round another way."""
    g = Grid(mode="none")
    g.set_rule((1, 1), "N", out=("E",))      # A goes straight to C
    g.set_rule((1, 1), "W", out=("N",))      # B goes up and round
    g.set_rule((1, 0), "S", out=("E",))
    g.set_rule((2, 0), "W", out=("S",))
    g.set_rule((2, 1), "W", op="add", k="held", store=10, out=("E",))
    g.set_rule((2, 1), "N", op="add", k="held", store=20, out=("E",))
    g.set_rule((3, 1), "W", out=("E",))
    return g


def run_order(g, order, value=42, at=(1, 1)):
    """Send the sources one at a time. Returns what leaves the grid."""
    g.reset()
    for source in order:
        g.inject(at, FROM[source], value)
        g.run()
    return [o[3] for o in g.outputs]


def cells_used(g):
    return len(g.rules)


# Longer reach: the join is at (0,1) and there are `relays` plain cells between
# it and the deciding cell. Use run_order(g, order, at=JOIN).
JOIN = (0, 1)


def long_link(relays, mark="keep"):
    """Shared link, path history. Relays keep or overwrite the history."""
    g = Grid(width=relays + 3, mode="path")
    for port in FROM.values():
        g.set_rule(JOIN, port, out=("E",))
    for x in range(1, relays + 1):
        g.set_rule((x, 1), "W", out=("E",), mark=mark)
    c = (relays + 1, 1)
    g.set_rule(c, "W", "N", op="add", k="held", store=10, out=("E",))
    g.set_rule(c, "W", "W", op="add", k="held", store=20, out=("E",))
    g.set_rule((relays + 2, 1), "W", out=("E",))
    return g


def long_separate(relays):
    """No history: B gets its own row of cells all the way along."""
    g = Grid(width=relays + 3, mode="none")
    c = relays + 1
    g.set_rule(JOIN, "N", out=("E",))
    g.set_rule(JOIN, "W", out=("N",))
    g.set_rule((0, 0), "S", out=("E",))
    for x in range(1, relays + 1):
        g.set_rule((x, 1), "W", out=("E",))
        g.set_rule((x, 0), "W", out=("E",))
    g.set_rule((c, 0), "W", out=("S",))
    g.set_rule((c, 1), "W", op="add", k="held", store=10, out=("E",))
    g.set_rule((c, 1), "N", op="add", k="held", store=20, out=("E",))
    g.set_rule((c + 1, 1), "W", out=("E",))
    return g
