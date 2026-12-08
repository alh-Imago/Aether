"""Aether simulator.

Option A: the history picks which stored rule runs.
Option B: each cell holds one byte (starts at 0). A rule can use it as its
operand (k="held") and can overwrite it afterwards (store="in", "out" or a
number).
Longer reach: a rule either writes its own history onto the packet it sends
(mark="own", the default) or passes the arriving history on (mark="keep").

A packet is a value plus one step of history. The receiving cell already knows
which port it came in on; the history says which port the SENDER got it on.

A cell is either one-input or two-input, never a mix: set_rule refuses it. A
two-input cell never acts on a single value.

Wait for partner (wait=True): an arrival with nothing to pair with joins the
cell's queue (separate from the held byte) and nothing is sent. An arrival from
a DIFFERENT port takes the OLDEST queued value and runs its own rule, feeding
them in the order they came: first (queued) op second (arriving). So only one
port's values are ever queued. The queue holds `depth` values; when it is full a
further arrival from that port is dropped (there is no backpressure yet).

Modes (set for the whole grid):
  none   rules see the arrival port only
  path   rules also see the history carried in the packet
  state  rules also see the port of the cell's own previous arrival
         (the control: same extra information size, held as cell state)

Timing: one hop per tick. Arrivals at one cell on the same tick are handled
one at a time in the order N, E, S, W. There is no backpressure yet.
"""
from collections import deque
from dataclasses import dataclass

PORTS = ("N", "E", "S", "W")
START = "-"   # no history: injected from outside, or first arrival at a cell
ANY = "*"     # rule matches any history
MODES = ("none", "path", "state")

STEP = {"N": (0, -1), "E": (1, 0), "S": (0, 1), "W": (-1, 0)}
OPPOSITE = {"N": "S", "E": "W", "S": "N", "W": "E"}

OPS = {
    "pass": lambda v, k: v,
    "add": lambda v, k: v + k,
    "sub": lambda v, k: v - k,
    "and": lambda v, k: v & k,
    "or": lambda v, k: v | k,
    "xor": lambda v, k: v ^ k,
    "ge": lambda v, k: v if v >= k else None,  # let through only if v >= k
}


@dataclass(frozen=True)
class Rule:
    op: str = "pass"
    k: object = 0  # a number, or "held"
    out: tuple = ()  # ports to send the result to
    store: object = None  # None, "in", "out" or a number
    mark: str = "own"  # history put on outgoing packets: "own" or "keep"
    wait: bool = False  # needs a partner from another port before it runs


@dataclass(frozen=True)
class Event:
    tick: int
    cell: tuple
    port: str
    history: str  # what the rule lookup was given
    value: int
    rule: object  # Rule used, or None if no rule matched
    result: object  # value sent on, or None if nothing was sent
    held_before: int = 0
    held_after: int = 0
    note: str = ""  # for wait rules: "waits", "full" (dropped) or "joins"
    first: object = None  # the queued value used by a join


class Grid:
    def __init__(self, width=4, height=4, mode="path", depth=16):
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        if depth < 1:
            raise ValueError("queue depth must be at least 1")
        self.width, self.height, self.mode = width, height, mode
        self.depth = depth  # queue length for wait rules
        self.rules = {}  # (x, y) -> {(port, history): Rule}
        self.reset()

    def reset(self):
        """Clear all run-time state. Rules are kept."""
        self.tick = 0
        self.last_port = {}
        self.held = {}  # (x, y) -> byte
        self.waiting = {}  # (x, y) -> (port, deque of values), only if not empty
        self.lost = 0  # arrivals dropped because a queue was full
        self.pending = []  # (cell, port, packet_history, value)
        self.events = []
        self.outputs = []  # (tick, cell, edge_port, value)

    def set_rule(self, cell, port, history=ANY, op="pass", k=0, out=(),
                 store=None, mark="own", wait=False):
        self._check_cell(cell)
        if wait:
            k = "held"  # the partner is the operand
        if port not in PORTS or history not in PORTS + (START, ANY):
            raise ValueError("bad port or history")
        if op not in OPS or any(p not in PORTS for p in out):
            raise ValueError("bad op or output port")
        if not (isinstance(k, int) or k == "held"):
            raise ValueError("k must be a number or 'held'")
        if not (store is None or isinstance(store, int) or store in ("in", "out")):
            raise ValueError("store must be None, 'in', 'out' or a number")
        if mark not in ("own", "keep"):
            raise ValueError("mark must be 'own' or 'keep'")
        if self.mode == "none" and history != ANY:
            raise ValueError("mode 'none' cannot match on history")
        if any(r.wait != bool(wait) for key, r in self.rules.get(cell, {}).items()
               if key != (port, history)):
            raise ValueError(f"cell {cell} cannot mix one-input and two-input rules")
        self.rules.setdefault(cell, {})[(port, history)] = Rule(op, k, tuple(out), store, mark, bool(wait))

    def inject(self, cell, port, value):
        """Send a value in from outside, arriving on the next tick processed."""
        self._check_cell(cell)
        if port not in PORTS:
            raise ValueError("bad port")
        self.pending.append((cell, port, START, value & 0xFF))

    def step(self):
        arrivals, self.pending = self.pending, []
        # Stable sort: cell first, then port order, so replay is exact.
        arrivals.sort(key=lambda a: (a[0][1], a[0][0], PORTS.index(a[1])))
        for cell, port, packet_history, value in arrivals:
            self._handle(cell, port, packet_history, value)
        self.tick += 1

    def run(self, max_ticks=100):
        """Run until nothing is in flight."""
        for _ in range(max_ticks):
            if not self.pending:
                return self.outputs
            self.step()
        if self.pending:
            raise RuntimeError(f"still active after {max_ticks} ticks (loop?)")
        return self.outputs

    def _handle(self, cell, port, packet_history, value):
        if self.mode == "path":
            history = packet_history
        elif self.mode == "state":
            history = self.last_port.get(cell, START)
        else:
            history = ANY
        self.last_port[cell] = port

        table = self.rules.get(cell, {})
        rule = table.get((port, history)) or table.get((port, ANY))
        held = self.held.get(cell, 0)
        result, note, first = None, "", None
        if rule and rule.wait:
            side, queue = self.waiting.get(cell, (port, None))
            if queue is None or side == port:
                queue = deque() if queue is None else queue
                if len(queue) < self.depth:
                    note = "waits"
                    queue.append(value)
                    self.waiting[cell] = (port, queue)
                else:
                    note = "full"
                    self.lost += 1
            else:
                note = "joins"
                first = queue.popleft()
                if not queue:
                    del self.waiting[cell]
        if rule and note not in ("waits", "full"):
            if note == "joins":
                result = OPS[rule.op](first, value)
            else:
                result = OPS[rule.op](value, held if rule.k == "held" else rule.k)
            if result is not None:
                result &= 0xFF
                for out in rule.out:
                    marked = port if rule.mark == "own" else packet_history
                    self._send(cell, marked, out, result)
            new = {None: None, "in": value, "out": result}.get(rule.store, rule.store)
            if new is not None:
                self.held[cell] = new & 0xFF
        self.events.append(
            Event(self.tick, cell, port, history, value, rule, result,
                  held, self.held.get(cell, 0), note, first))

    def _send(self, cell, history, out, value):
        x, y = cell[0] + STEP[out][0], cell[1] + STEP[out][1]
        if 0 <= x < self.width and 0 <= y < self.height:
            self.pending.append(((x, y), OPPOSITE[out], history, value))
        else:
            self.outputs.append((self.tick, cell, out, value))

    def _check_cell(self, cell):
        x, y = cell
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise ValueError(f"cell {cell} is off the grid")
