"""Ready-made setups for the front end."""


def _rule(x, y, port, out=(), history="*", op="pass", k=0, store=None, mark="own",
          wait=False):
    return {"x": x, "y": y, "port": port, "history": history, "op": op, "k": k,
            "out": list(out), "store": store, "mark": mark, "wait": wait}


def _setup(rules, mode="path"):
    return {"width": 4, "height": 4, "mode": mode, "rules": rules}


# NOT a two-input cell: north is kept as the held byte, and west is added to
# whatever is held, which is 0 if north has not arrived. N1 first, then W1.
HELD_VALUE = _setup([
    _rule(0, 1, "W", ["E"]),
    _rule(1, 0, "N", ["S"]),
    _rule(1, 1, "N", store="in"),
    _rule(1, 1, "W", ["E"], op="add", k="held"),
    _rule(2, 1, "W", ["E"]),
    _rule(3, 1, "W", ["E"]),
])

# Two streams share row 0 and are split by history. Feed N0 and W0.
SHARED_ROAD = _setup([
    _rule(0, 0, "N", ["E"]),
    _rule(0, 0, "W", ["E"]),
    _rule(1, 0, "W", ["E"], mark="keep"),
    _rule(2, 0, "W", ["E"], mark="keep"),
    _rule(3, 0, "W", ["E"], history="N"),
    _rule(3, 0, "W", ["N"], history="W"),
])

# A running total along row 2. Feed W2 with several numbers.
RUNNING_TOTAL = _setup([
    _rule(0, 2, "W", ["E"], op="add", k="held", store="out"),
    _rule(1, 2, "W", ["E"]),
    _rule(2, 2, "W", ["E"]),
    _rule(3, 2, "W", ["E"]),
])

# Cell 1,1 waits until both N1 and W1 have arrived, then adds them. The next
# cell reads the history to see which came second: the sum leaves at E1 if N
# was first, or at N2 if W was first.
WAIT_FOR_BOTH = _setup([
    _rule(0, 1, "W", ["E"]),
    _rule(1, 0, "N", ["S"]),
    _rule(1, 1, "N", ["E"], op="add", k="held", wait=True),
    _rule(1, 1, "W", ["E"], op="add", k="held", wait=True),
    _rule(2, 1, "W", ["E"], history="W"),
    _rule(2, 1, "W", ["N"], history="N"),
    _rule(2, 0, "S", ["N"]),
    _rule(3, 1, "W", ["E"]),
])

# A queue at cell 1,1. Send several numbers into N1 and run: they stack up. Then
# send as many into W1: they pair off oldest first, N minus W.
PIPELINE = _setup([
    _rule(0, 1, "W", ["E"]),
    _rule(1, 0, "N", ["S"]),
    _rule(1, 1, "N", ["E"], op="sub", k="held", wait=True),
    _rule(1, 1, "W", ["E"], op="sub", k="held", wait=True),
    _rule(2, 1, "W", ["E"]),
    _rule(3, 1, "W", ["E"]),
])

EXAMPLES = {"pipeline queue": PIPELINE, "wait for both": WAIT_FOR_BOTH, "held value (can run with 0)": HELD_VALUE, "shared road": SHARED_ROAD,
            "running total": RUNNING_TOTAL}
