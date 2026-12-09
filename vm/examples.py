"""Ready-made setups for the front end."""


def _rule(x, y, port, out=(), history="*", op="pass", k=0, store=None, mark="own",
          swap=False, turn=False, link=0, fade=0):
    return {"x": x, "y": y, "port": port, "history": history, "op": op, "k": k,
            "out": out if out == "opposite" else list(out), "store": store,
            "mark": mark, "swap": swap, "turn": turn, "link": link, "fade": fade}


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

# Where AND when, at cell 1,1. N then W: subtract, out at E1.
# W then N: add, out at N1.
WHERE_AND_WHEN = _setup([
    _rule(0, 1, "W", ["E"]),
    _rule(1, 0, "N", ["S"]),
    _rule(1, 0, "S", ["N"]),
    _rule(1, 1, "NW", ["E"], op="sub"),
    _rule(1, 1, "WN", ["N"], op="add"),
    _rule(2, 1, "W", ["E"]),
    _rule(3, 1, "W", ["E"]),
])

# Cell 1,1 waits until both N1 and W1 have arrived, then adds them. The next
# cell reads the history to see which came second: the sum leaves at E1 if N
# was first, or at N2 if W was first.
WAIT_FOR_BOTH = _setup([
    _rule(0, 1, "W", ["E"]),
    _rule(1, 0, "N", ["S"]),
    _rule(1, 1, "NW", ["E"], op="add"),
    _rule(1, 1, "WN", ["E"], op="add"),
    _rule(2, 1, "W", ["E"], history="W"),
    _rule(2, 1, "W", ["N"], history="N"),
    _rule(2, 0, "S", ["N"]),
    _rule(3, 1, "W", ["E"]),
])

# A queue at cell 1,1. Send several numbers into N1 and run: they stack up. Then
# send as many into W1. WHERE fixes the sum, so it is always N minus W,
# whichever side is ahead.
PIPELINE = _setup([
    _rule(0, 1, "W", ["E"]),
    _rule(1, 0, "N", ["S"]),
    _rule(1, 1, "NW", ["E"], op="sub"),
    _rule(1, 1, "WN", ["E"], op="sub", swap=True),
    _rule(2, 1, "W", ["E"]),
    _rule(3, 1, "W", ["E"]),
])

# Cell 1,1 computes N minus W and steers by the sign. Every other cell is plain
# wire (each side to its opposite). Send into N1 and W1:
#   zero      leaves S1 and E1
#   positive  leaves W1 and S1 (turned clockwise)
#   negative  leaves E1 and N1 (turned anticlockwise)
_WIRES = [_rule(x, y, side, "opposite")
          for y in range(4) for x in range(4) if (x, y) != (1, 1) for side in "NESW"]
TURN_BY_SIGN = _setup(_WIRES + [
    _rule(1, 1, "NW", "opposite", op="sub", turn=True),
    _rule(1, 1, "WN", "opposite", op="sub", swap=True, turn=True),
])

# As "turn by sign", but cell 1,1 learns, about two separate pairs of sides.
#   subject one: N1 and W1 (N minus W)
#   subject two: S1 and E1 (E minus S)
# An answer goes straight until its link has met 3 times, then the lean turns it.
# Each link loses strength for every 3 times the cell is busy with another one.
# Reset keeps what was learned; Forget links wipes it.
LEARNING_LINK = _setup(_WIRES + [
    _rule(1, 1, "NW", "opposite", op="sub", link=3, fade=3),
    _rule(1, 1, "WN", "opposite", op="sub", swap=True, link=3, fade=3),
    _rule(1, 1, "ES", "opposite", op="sub", link=3, fade=3),
    _rule(1, 1, "SE", "opposite", op="sub", swap=True, link=3, fade=3),
])

# Two levels. Cells 1,1 and 2,2 each learn about their own pair of inputs:
#   1,1   N1 and W1 (N minus W)    not yet established: out at E1
#   2,2   N2 and E2 (N minus E)    not yet established: out at S2
# Once a link there is strong enough, its answers turn instead, into cell 1,2,
# which learns whether those two established answers go together (adds them):
#   1,2   not yet established: out at S1.   Established: out at W2.
# So anything at W2 says: both pairs are established AND they keep meeting.
_LEVELS = {(1, 1), (2, 2), (1, 2)}


def _linked_pair(x, y, a, b, out, op):
    """Both arrival orders of one linked pair; a sub is always a minus b."""
    return [_rule(x, y, a + b, [out], op=op, link=3, fade=3),
            _rule(x, y, b + a, [out], op=op, swap=op == "sub", link=3, fade=3)]


TWO_LEVELS = _setup(
    [_rule(x, y, side, "opposite") for y in range(4) for x in range(4)
     if (x, y) not in _LEVELS for side in "NESW"]
    + _linked_pair(1, 1, "N", "W", "E", "sub")
    + _linked_pair(2, 2, "N", "E", "S", "sub")
    + _linked_pair(1, 2, "N", "E", "S", "add"))

# The learning cell with a table and a web already filled in: door then key were
# met six times before, so a brand new cell turns that traffic on its first pair.
# Clear the web (Forget links) and the same pair goes straight.
WEB_CARRIES_OVER = dict(LEARNING_LINK, context={
    "names": [["door", 9], ["key", 4]], "web": [["door", "key", 6, 6]], "fade": 0, "seed": 7})

EXAMPLES = {"web carries over": WEB_CARRIES_OVER, "two levels": TWO_LEVELS, "learning link": LEARNING_LINK, "turn by sign": TURN_BY_SIGN, "where and when": WHERE_AND_WHEN, "pipeline queue": PIPELINE,
             "wait for both": WAIT_FOR_BOTH, "held value (can run with 0)": HELD_VALUE, "shared road": SHARED_ROAD,
            "running total": RUNNING_TOTAL}
