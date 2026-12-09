"""Aether simulator.

Option A: the history picks which stored rule runs.
Option B: each cell holds one byte (starts at 0). A rule can use it as its
operand (k="held") and can overwrite it afterwards (store="in", "out" or a
number).
Longer reach: a rule either writes its own history onto the packet it sends
(mark="own", the default) or passes the arriving history on (mark="keep").

A packet is a value plus one step of history. The receiving cell already knows
which port it came in on; the history says which port the SENDER got it on.

Where and when: a rule is keyed by a side, or by an ORDERED PAIR of sides.
  "N"   one input: a value from N is acted on at once
  "NW"  two inputs: a value from N, then one from W
Four sides give 4 singles and 12 ordered pairs, 16 entries. A side is either
one-input or paired, never both: set_rule refuses it. A paired side never acts
on a single value.

A value on a paired side takes the OLDEST value queued from a partner side and
runs the rule for that order: first op second (swap=True: second op first). If
that order has no rule, both are used up and nothing is sent. With no partner
queued it joins its own side's queue (separate from the held byte). Each queue
holds `depth` values; when full, a further arrival is dropped (there is no
backpressure yet). Pair rules do not look at history.

Outputs: a list of sides, or "opposite": the side opposite each input (one for a
single, two for a pair, so N then W sends to S and E). With turn=True the
result, read as a signed byte, rotates those outputs one step: positive
clockwise, negative anticlockwise, zero not at all.

Weighted link (link=T, 1 to 7, instead of turn): each entry keeps two numbers.
  strength  0 to 7: how related the inputs are now. Up one every time the entry
            is used, whatever the result.
  lean      -8 to +7: which way. Up one for a positive result, down one for a
            negative one, unchanged for zero or a blocked result.
While strength is under T the outputs go straight. From T up, the lean steers:
above zero clockwise, below zero anticlockwise. Both are updated first.
Fading (fade=F, 1 to 15; 0 = never): a link loses one strength for every F times
the same cell runs OTHER entries since this one was last used. Time alone does
nothing. At strength 0 the link is forgotten, lean included. Nothing locks.
reset() forgets links unless keep_links=True.

Expiry (expire=E on the grid; 0 = never): a waiting value is dropped once E
further arrivals have come to its cell without taking it. Arrivals count, not
ticks: a quiet cell keeps what it holds. An arrival that does take it wins.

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
E_HELD = 1    # error code: values held for a cell that took nothing for the watchdog time
E_ORPHAN = 2  # error code: values left queued with no partner when the run settled
START = "-"   # no history: injected from outside, or first arrival at a cell
ANY = "*"     # rule matches any history
LEAN_MIN, LEAN_MAX = -8, 7
STRENGTH_MAX = 7
FADE_MAX = 15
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
    out: object = ()  # ports to send the result to, or "opposite"
    store: object = None  # None, "in", "out" or a number
    mark: str = "own"  # history put on outgoing packets: "own" or "keep"
    swap: bool = False  # pair rules: compute "second op first"
    turn: bool = False  # rotate the outputs by the sign of the result
    link: int = 0  # 1 to 7: learn a link; it steers once this strong
    fade: int = 0  # 1 to 15: lose strength per this many other firings here


def sign(byte):
    """-1, 0 or 1 for a byte read as signed."""
    return 0 if byte == 0 else 1 if byte < 128 else -1


def turning(rule, result, link=(0, 0)):
    """Steps clockwise (-1, 0 or 1) for a rule's outputs."""
    if rule.link:
        strength, lean = link[0], link[1]
        return (lean > 0) - (lean < 0) if strength >= rule.link else 0
    return sign(result) if rule.turn else 0


def outputs(rule, inputs, result, link=(0, 0)):
    """The sides a rule sends to, given the input side(s) and the result."""
    sides = ([OPPOSITE[p] for p in inputs] if rule.out == "opposite"
             else list(rule.out))
    step = turning(rule, result, link)
    if step:
        sides = [PORTS[(PORTS.index(p) + step) % 4] for p in sides]  # NESW = clockwise
    return tuple(sides)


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
    note: str = ""  # paired sides: "waits", "full", "joins" or "unmatched"
    first: object = None  # the queued value used up by this arrival
    first_port: str = ""  # and the side it came from
    sent: tuple = ()  # the sides the result actually went to
    link: object = None  # ((strength, lean) before, after) for a linked rule
    faded: tuple = ()  # (entry, strength now) for links that lost strength
    expired: tuple = ()  # (side, value) of waiting values dropped as too old


class Grid:
    def __init__(self, width=4, height=4, mode="path", depth=16, expire=0, when_full="wait", port_turn="fixed", watchdog=0, scan=False):
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        if depth < 1:
            raise ValueError("queue depth must be at least 1")
        self.width, self.height, self.mode = width, height, mode
        self.depth = depth  # queue length on paired sides
        if expire < 0:
            raise ValueError("expire must be 0 (never) or more")
        self.expire = expire  # arrivals a waiting value survives
        self.cell_expire = {}  # (x, y) -> this cell's own number instead of the grid-wide one (0 = never)
        if watchdog < 0:
            raise ValueError("watchdog must be 0 (off) or more")
        # Watchdog: a cell with a value held for it that takes nothing for this many ticks raises an
        # error flag (code E_HELD) naming the cell and the held sides. It only reports; the grid is
        # unchanged. A flag can be a false one (a late partner); the host sorts that out.
        self.watchdog = watchdog
        # scan=False: the watchdog number is ticks, counted exactly per cell (a study version).
        # scan=True: one scanner visits one cell per tick, round and round. A cell only sets a
        # "took data" bit and shows whether it is blocked; the scanner keeps the strikes, so the
        # number is laps: a cell blocked with no data taken on that many visits in a row is flagged.
        self.scan = scan
        self.cell_watchdog = {}   # (x, y) -> its own number instead of the grid-wide one (0 = off)
        if port_turn not in ("fixed", "rotate"):
            raise ValueError("port_turn must be 'fixed' or 'rotate'")
        # Which port goes first when values reach one cell in the same tick. "fixed": N, E, S, W
        # always. "rotate": the starting port moves on one place each time a cell had a tie.
        self.port_turn = port_turn
        self.turn = {}      # cell -> where its rotation starts
        self.ties = 0       # ticks in which one cell had more than one arrival
        if when_full not in ("wait", "drop"):
            raise ValueError("when_full must be 'wait' or 'drop'")
        # "wait": a value for a full queue stays suspended and is tried again each tick, and a cell
        # with an output stuck takes nothing new (as on the board). "drop": it is lost and counted.
        self.when_full = when_full
        self.rules = {}  # (x, y) -> {(port, history): Rule}
        self.links = {}  # (cell, (port, history)) -> (strength, lean, missed)
        self.pair_hook = None   # optional: (cell, key, first, value, result) -> ((before), (after)) for the pair of values that just met
        self.pair_steer = False  # steer by the pair's own link instead of the route's
        # A small per-cell table of pair links, as a LUT RAM would hold it. 0 slots = off.
        # Each slot: a tag (to spot another pair landing on it), strength, lean.
        self.pair_slots = 0
        self.pair_tag = 8        # tag bits kept per slot; 16 means the whole pair (exact)
        self.pair_policy = "age" # on a clash: "age" (the resident loses 1 strength, the newcomer waits its turn) or "steal"
        self.slot_clashes = 0    # joins that found their slot held by a different pair
        self.slot_lost = 0       # of those, joins that got no slot (steered straight)
        self.prior = None  # optional: (cell, key, first, value) -> (strength, lean) to start a new link from
        self.reset()

    def reset(self, keep_links=False):
        """Clear all run-time state. Rules are kept."""
        if not keep_links:
            self.links = {}
            self.pair_table = {}
            self.slot_clashes = self.slot_lost = 0
        self.tick = 0
        self.last_port = {}
        self.held = {}  # (x, y) -> byte
        self.waiting = {}  # (x, y) -> {side: deque of (order, value)}, no empties
        self.arrivals = 0  # counts queued values, to find the oldest
        self.lost = 0  # arrivals dropped because a queue was full
        self.seen = {}  # (x, y) -> arrivals at this cell so far
        self.born = {}  # queued value's order number -> its cell's count then
        self.expired = 0  # waiting values dropped as too old
        self.pending = []  # (cell, port, packet_history, value)
        self.senders = []  # the cell that sent each pending packet (None from outside), same order
        self.waited = 0    # packet-ticks spent suspended because a queue was full
        self.turn = {}
        self.ties = 0
        self.quiet = {}     # cell -> ticks held with nothing taken
        self.scan_at = 0    # scanner: next cell to visit (row by row)
        self.progress = set()   # cells that took data since the scanner last looked
        self.strikes = {}   # scanner: cell -> visits in a row blocked with no data
        self.flagged = set()  # cells already flagged in this quiet spell
        self.errors = []    # (tick, code, cell, detail), oldest first, kept to the last 200
        self.deadlocked = False  # nothing could be taken: every packet is waiting for space that never comes
        self.events = []
        self.outputs = []  # (tick, cell, edge_port, value)

    def set_rule(self, cell, port, history=ANY, op="pass", k=0, out=(),
                 store=None, mark="own", swap=False, turn=False, link=0,
                 fade=0):
        self._check_cell(cell)
        pair = len(port) == 2
        if pair:
            if port[0] not in PORTS or port[1] not in PORTS or port[0] == port[1]:
                raise ValueError("a pair is two different sides, such as 'NW'")
            if history != ANY:
                raise ValueError("pair rules do not look at history")
            k = "held"  # the partner is the operand
        elif port not in PORTS or history not in PORTS + (START, ANY):
            raise ValueError("bad port or history")
        if swap and not pair:
            raise ValueError("only a pair can be swapped")
        if out != "opposite":
            out = tuple(out)
        if op not in OPS or (out != "opposite" and any(p not in PORTS for p in out)):
            raise ValueError("bad op or output port")
        if not (isinstance(k, int) or k == "held"):
            raise ValueError("k must be a number or 'held'")
        if not (store is None or isinstance(store, int) or store in ("in", "out")):
            raise ValueError("store must be None, 'in', 'out' or a number")
        if mark not in ("own", "keep"):
            raise ValueError("mark must be 'own' or 'keep'")
        if self.mode == "none" and history != ANY:
            raise ValueError("mode 'none' cannot match on history")
        if not (isinstance(link, int) and 0 <= link <= STRENGTH_MAX):
            raise ValueError(f"link strength needed must be 1 to {STRENGTH_MAX}, or 0")
        if not (isinstance(fade, int) and 0 <= fade <= FADE_MAX):
            raise ValueError(f"fade must be 1 to {FADE_MAX}, or 0 for never")
        if fade and not link:
            raise ValueError("only a link can fade")
        if link and turn:
            raise ValueError("steer by the value or by the link, not both")
        for other, _ in self.rules.get(cell, {}):
            if (len(other) == 2) != pair and set(other) & set(port):
                raise ValueError(f"cell {cell}: a side cannot be both one-input and paired")
        self.rules.setdefault(cell, {})[(port, history)] = Rule(
            op, k, out, store, mark, bool(swap), bool(turn), link, fade)
        self.links.pop((cell, (port, history)), None)  # a new rule starts fresh

    def inject(self, cell, port, value):
        """Send a value in from outside, arriving on the next tick processed."""
        self._check_cell(cell)
        if port not in PORTS:
            raise ValueError("bad port")
        self.pending.append((cell, port, START, value & 0xFF))
        self.senders.append(None)

    def step(self):
        arrivals, self.pending = self.pending, []
        senders, self.senders = self.senders, []
        senders += [None] * (len(arrivals) - len(senders))   # packets put in by hand
        # Stable sort: cell first, then port order, so replay is exact.
        counts = {}
        for a in arrivals:
            counts[a[0]] = counts.get(a[0], 0) + 1
        tied = {c for c, n in counts.items() if n > 1}
        self.ties += len(tied)
        start = self.turn if self.port_turn == "rotate" else {}
        order = sorted(range(len(arrivals)), key=lambda i: (
            arrivals[i][0][1], arrivals[i][0][0],
            (PORTS.index(arrivals[i][1]) - start.get(arrivals[i][0], 0)) % len(PORTS)))
        if self.port_turn == "rotate":
            for c in tied:
                self.turn[c] = (self.turn.get(c, 0) + 1) % len(PORTS)
        held = self._suspended(arrivals, senders) if self.when_full == "wait" else set()
        handled = 0
        taken = set()
        kept, kept_by = [], []
        for i in order:
            cell, port, packet_history, value = arrivals[i]
            if i not in held and self.when_full == "wait" and self._full(cell, port):
                held.add(i)    # filled up during this tick: wait for the next
            if i in held:
                kept.append(arrivals[i])
                kept_by.append(senders[i])
                self.waited += 1
                continue
            self._handle(cell, port, packet_history, value)
            handled += 1
            taken.add(cell)
        self.progress |= taken
        held_by = self._watch(kept, taken)
        self.pending = kept + self.pending      # suspended ones go first, so order is kept
        self.senders = kept_by + self.senders
        self.deadlocked = bool(arrivals) and handled == 0 and len(kept) == len(arrivals)
        if self.deadlocked:     # nothing can ever move again, so no need to wait out the watchdog
            for cell, ports in ([] if self.scan else held_by.items()):
                if (self.watchdog or self.cell_watchdog.get(cell)) and cell not in self.flagged:
                    self._flag(cell, ports)
        self.tick += 1

    def _watch(self, kept, taken):
        """Count ticks a cell has had values held for it and taken none; flag at its limit."""
        held = {}
        for cell, port, _, _ in kept:
            if port not in held.setdefault(cell, []):
                held[cell].append(port)
        if self.scan:
            self._scan(held)
            return held
        self.quiet = {c: (0 if c in taken else self.quiet.get(c, 0) + 1) for c in held}
        self.flagged &= {c for c, n in self.quiet.items() if n}
        for cell, n in self.quiet.items():
            limit = self.cell_watchdog.get(cell, self.watchdog)
            if limit and n >= limit and cell not in self.flagged:
                self._flag(cell, held[cell])
        return held

    def _scan(self, held):
        """One scanner visit: look at one cell, count a strike if it is blocked and took no data
        since the last look, otherwise clear its strikes (and its flag, so it can raise another)."""
        cell = (self.scan_at % self.width, self.scan_at // self.width)
        self.scan_at = (self.scan_at + 1) % (self.width * self.height)
        if cell in held and cell not in self.progress:
            self.strikes[cell] = self.strikes.get(cell, 0) + 1
        else:
            self.strikes.pop(cell, None)
            self.flagged.discard(cell)
        self.progress.discard(cell)
        limit = self.cell_watchdog.get(cell, self.watchdog)
        if limit and self.strikes.get(cell, 0) >= limit and cell not in self.flagged:
            self._flag(cell, held[cell])

    def scan_pending(self):
        """Is the scanner still to flag a blocked cell? (A stalled grid keeps ticking until it has.)"""
        if not self.scan:
            return False
        cells = {a[0] for a in self.pending}
        return any((self.cell_watchdog.get(c, self.watchdog)) and c not in self.flagged for c in cells)

    def _flag(self, cell, ports):
        self.flagged.add(cell)
        self.errors.append((self.tick, E_HELD, cell, "".join(sorted(ports, key=PORTS.index))))
        del self.errors[:-200]

    def _full(self, cell, port):
        """Would a value arriving on this side find a full queue and no partner?"""
        table = self.rules.get(cell, {})
        partners = {p for key, _ in table if len(key) == 2 and port in key
                    for p in key if p != port}
        if not partners:
            return False
        queues = self.waiting.get(cell, {})
        if any(side in queues for side in partners):
            return False
        return len(queues.get(port, ())) >= self.depth

    def _suspended(self, arrivals, senders):
        """Which packets cannot be taken this tick: those for a full queue, and
        those for a cell whose own output is stuck (it takes nothing until it
        can send). Settled by repeating, because one stall causes the next."""
        held = {i for i, (cell, port, _, _) in enumerate(arrivals) if self._full(cell, port)}
        while True:
            stuck = {senders[i] for i in held if senders[i] is not None}
            more = {i for i, a in enumerate(arrivals) if a[0] in stuck and i not in held}
            if not more:
                return held
            held |= more

    def run(self, max_ticks=100):
        """Run until nothing is in flight."""
        for _ in range(max_ticks):
            if not self.pending:
                return self.outputs
            self.step()
            if self.deadlocked:
                raise RuntimeError("stalled: every waiting value needs space that only another waiting value could free")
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
        count = self.seen[cell] = self.seen.get(cell, 0) + 1

        table = self.rules.get(cell, {})
        held = self.held.get(cell, 0)
        result, note, first, first_port, rule = None, "", None, "", None
        sent, change, faded = (), None, ()
        partners = {p for key, _ in table if len(key) == 2 and port in key
                    for p in key if p != port}
        if partners:
            history = ANY
            queues = self.waiting.setdefault(cell, {})
            ready = [side for side in partners if side in queues]
            if ready:
                first_port = min(ready, key=lambda side: queues[side][0][0])
                order, first = queues[first_port].popleft()
                del self.born[order]
                if not queues[first_port]:
                    del queues[first_port]
                key = (first_port + port, ANY)
                rule = table.get(key)
                note = "joins" if rule else "unmatched"
            elif len(queues.get(port, ())) < self.depth:
                note = "waits"
                self.arrivals += 1
                queues.setdefault(port, deque()).append((self.arrivals, value))
                self.born[self.arrivals] = count
            else:
                note = "full"
                self.lost += 1
            if not queues:
                del self.waiting[cell]
        else:
            key = (port, history) if (port, history) in table else (port, ANY)
            rule = table.get(key)
        if rule:
            if note == "joins":
                a, b = (value, first) if rule.swap else (first, value)
                result = OPS[rule.op](a, b)
            else:
                result = OPS[rule.op](value, held if rule.k == "held" else rule.k)
            if result is not None:
                result &= 0xFF
            now = (0, 0)
            if rule.link:   # meeting counts even if the result is blocked
                start = self.links.get((cell, key))
                if start is None:   # a new link may start from what is already known
                    seed = self.prior(cell, key, first, value) if self.prior and note == "joins" else None
                    start = tuple(seed) + (0,) if seed else (0, 0, 0)
                strength, lean, _ = start
                now = (min(STRENGTH_MAX, strength + 1),
                       max(LEAN_MIN, min(LEAN_MAX, lean + (
                           0 if result is None else sign(result)))))
                self.links[(cell, key)] = now + (0,)
                change = ((strength, lean), now)
                if self.pair_slots and note == "joins":
                    change = self._slot(cell, first_port + port, first, value, result)
                    now = change[1]
                elif self.pair_hook and note == "joins":
                    counted = self.pair_hook(cell, key, first, value, result)
                    if counted and self.pair_steer:   # the pair's own link steers
                        change = counted
                        now = counted[1]
            faded = self._fade(cell, key, table)
            if result is not None:
                inputs = (first_port, port) if note == "joins" else (port,)
                sent = outputs(rule, inputs, result, now)
                for out in sent:
                    marked = port if rule.mark == "own" else packet_history
                    self._send(cell, marked, out, result)
            new = {None: None, "in": value, "out": result}.get(rule.store, rule.store)
            if new is not None:
                self.held[cell] = new & 0xFF
        expired = self._expire(cell, count)
        self.events.append(
            Event(self.tick, cell, port, history, value, rule, result,
                  held, self.held.get(cell, 0), note, first, first_port, sent,
                  change, faded, expired))

    def _slot(self, cell, route, first, value, result):
        """The pair's own link in a small direct-mapped table: ((before), (after)).
        Two cheap hashes of the route and the two bytes: one picks the slot, one is
        the tag kept to notice a different pair on the same slot."""
        r = PORTS.index(route[0]) * 4 + PORTS.index(route[1])
        pick = (first ^ ((value << 3 | value >> 5) & 0xFF) ^ (r << 4)) & 0xFF
        mix = (first * 31 + value * 17 + r * 5) & 0xFF
        tag = (first, value, r) if self.pair_tag >= 16 else mix & ((1 << self.pair_tag) - 1)
        slot = pick & (self.pair_slots - 1) if self.pair_slots <= 256 else (first, value, r)  # beyond 256: no hashing (a study ceiling)
        table = self.pair_table.setdefault(cell, {})
        held = table.get(slot)
        delta = 0 if result is None else sign(result)
        if held is not None and held[0] != tag:
            self.slot_clashes += 1
            if self.pair_policy == "age" and held[1] > 1:
                held[1] -= 1               # the resident is weakened; the newcomer goes straight
                self.slot_lost += 1
                return (0, 0), (0, 0)
            if self.pair_policy == "age":
                held = None                # the resident faded out: the newcomer takes the slot
            else:
                held = None                # steal
        before = (0, 0) if held is None else (held[1], held[2])
        after = (min(STRENGTH_MAX, before[0] + 1),
                 max(LEAN_MIN, min(LEAN_MAX, before[1] + delta)))
        table[slot] = [tag, after[0], after[1]]
        return before, after

    def _expire(self, cell, count):
        """Drop this cell's waiting values that have been passed over too often."""
        queues = self.waiting.get(cell)
        limit = self.cell_expire.get(cell, self.expire)
        if not limit or not queues:
            return ()
        gone = []
        for side, queue in list(queues.items()):
            while queue and count - self.born[queue[0][0]] >= limit:
                order, value = queue.popleft()
                del self.born[order]
                gone.append((side, value))
            if not queue:
                del queues[side]
        if not queues:
            del self.waiting[cell]
        self.expired += len(gone)
        return tuple(gone)

    def _fade(self, cell, used, table):
        """Entry `used` just ran: the cell's other links have been passed over."""
        faded = []
        for key, rule in table.items():
            if key == used or not rule.fade or (cell, key) not in self.links:
                continue
            strength, lean, missed = self.links[(cell, key)]
            missed += 1
            if missed >= rule.fade:
                strength, missed = strength - 1, 0
                faded.append((key, strength))
            if strength:
                self.links[(cell, key)] = (strength, lean, missed)
            else:
                del self.links[(cell, key)]
        return tuple(faded)

    def _send(self, cell, history, out, value):
        x, y = cell[0] + STEP[out][0], cell[1] + STEP[out][1]
        if 0 <= x < self.width and 0 <= y < self.height:
            self.pending.append(((x, y), OPPOSITE[out], history, value))
            self.senders.append(cell)
        else:
            self.outputs.append((self.tick, cell, out, value))

    def _check_cell(self, cell):
        x, y = cell
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise ValueError(f"cell {cell} is off the grid")
