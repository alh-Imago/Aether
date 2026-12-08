"""Aether simulator, option A: the history picks which stored operation runs.

A packet is a value plus one step of history. The receiving cell already knows
which port it came in on; the history says which port the SENDER got it on.

Modes (set for the whole grid):
  none   rules see the arrival port only
  path   rules also see the history carried in the packet
  state  rules also see the port of the cell's own previous arrival
         (the control: same extra information size, held as cell state)

Timing: one hop per tick. Arrivals at one cell on the same tick are handled
one at a time in the order N, E, S, W. There is no backpressure yet.
"""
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
    k: int = 0
    out: tuple = ()  # ports to send the result to


@dataclass(frozen=True)
class Event:
    tick: int
    cell: tuple
    port: str
    history: str  # what the rule lookup was given
    value: int
    rule: object  # Rule used, or None if no rule matched
    result: object  # value sent on, or None if nothing was sent


class Grid:
    def __init__(self, width=4, height=4, mode="path"):
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        self.width, self.height, self.mode = width, height, mode
        self.rules = {}  # (x, y) -> {(port, history): Rule}
        self.reset()

    def reset(self):
        """Clear all run-time state. Rules are kept."""
        self.tick = 0
        self.last_port = {}
        self.pending = []  # (cell, port, packet_history, value)
        self.events = []
        self.outputs = []  # (tick, cell, edge_port, value)

    def set_rule(self, cell, port, history=ANY, op="pass", k=0, out=()):
        self._check_cell(cell)
        if port not in PORTS or history not in PORTS + (START, ANY):
            raise ValueError("bad port or history")
        if op not in OPS or any(p not in PORTS for p in out):
            raise ValueError("bad op or output port")
        if self.mode == "none" and history != ANY:
            raise ValueError("mode 'none' cannot match on history")
        self.rules.setdefault(cell, {})[(port, history)] = Rule(op, k, tuple(out))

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
        result = None
        if rule:
            result = OPS[rule.op](value, rule.k)
            if result is not None:
                result &= 0xFF
                for out in rule.out:
                    self._send(cell, port, out, result)
        self.events.append(
            Event(self.tick, cell, port, history, value, rule, result))

    def _send(self, cell, came_in_on, out, value):
        x, y = cell[0] + STEP[out][0], cell[1] + STEP[out][1]
        if 0 <= x < self.width and 0 <= y < self.height:
            self.pending.append(((x, y), OPPOSITE[out], came_in_on, value))
        else:
            self.outputs.append((self.tick, cell, out, value))

    def _check_cell(self, cell):
        x, y = cell
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise ValueError(f"cell {cell} is off the grid")
