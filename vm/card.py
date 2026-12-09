"""The card as a target for the same commands as the simulator.

A Card wraps a link to the pair board (host.aether_host.SerialLink, or anything with write() and read()).
The Session stays the one place for rules, names, web and contexts; the Card follows it:

    rules      sent to the board whenever they have changed since the last run (stale), as one load
    send/run   each queued value goes in as a packet, the board settles, the next goes in (as host/pairs.py)
    outputs    come back into session.outputs, so `show outputs` and the page read them as always
    links      read back from the board after a run into session.grid.links
    watchdog   the board's own one (D limit shift): one setting for all cells, `limit` scanner laps (0 = off,
               1..3) and one visit per 2**shift clocks; flags are read with F and shown as E1 errors
    clear      X forgets the flags

What the card does not do: it works on numbers. The names table, the web, the matcher and the jobs stay on
the host, because the board has nothing to hold them (and no command to write link state). Values with a
name are turned into numbers before they are sent, exactly as for the simulator.
"""
import time

from host.aether_host import SerialLink, edge_to_cell, find_port, load_frames, packet_frame, pair_config
from host.pairs import H, W, identify, linked_entries, read_links
from sim.grid import E_HELD

OUT_KEPT = 50


class Card:
    def __init__(self, link, shift=10):
        self.link = link
        self.stale = True          # the board has not been given the Session's rules yet
        self.shift = shift         # watchdog: one scanner visit per 2**shift clocks
        self.limit = 0
        self.count = 0             # outputs seen, used as their "tick" (the card has no tick to read)
        self.pipeline = True       # jobs send a stream as bursts (run_pairs), not a packet and an answer at a time
        self.stray = 0             # bytes found waiting from the board at a reload or reset, and thrown away
        identify(link)
        self.has_flags = self._probe_flags()

    def _probe_flags(self):
        """Does this build answer the flag read? Builds from before the watchdog command stay silent."""
        self.link.write(b"F")
        try:
            return self.link.read(1, timeout=0.5) == b"f" and len(self.link.read(2)) == 2
        except TimeoutError:
            return False

    @classmethod
    def open(cls, port=None, **kw):
        port = port or find_port()
        if not port:
            raise ValueError("Tang serial port not found (or more than one): give the port, e.g. /dev/ttyUSB2")
        return cls(SerialLink(port), **kw)

    # ---- rules ------------------------------------------------------------------------------
    def load(self, session):
        problems = session.board_check()
        if problems:
            raise ValueError("this setup cannot go on the card: " + "; ".join(problems))
        if (session.grid.width, session.grid.height) != (W, H):
            raise ValueError(f"the card is {W} x {H}: set the grid to match")
        self.stray += self.drain()                 # anything still arriving belongs to the run before
        self.link.write(load_frames(session.grid, pair_config))
        self.reset(drain=False)
        self.stale = False
        session.grid.links = {}                    # a load starts the board's links fresh
        if self.limit:
            self.watchdog(self.limit, self.shift)  # a load must not lose the watchdog setting

    def drain(self, quiet=0.03):
        """Read and throw away whatever the board still has to say. Returns how many bytes."""
        n = 0
        while True:
            try:
                self.link.read(1, timeout=quiet)
            except TimeoutError:
                return n
            n += 1

    def reset(self, drain=True):
        if drain:
            self.stray += self.drain(0.01)
        self.link.write(b"R")
        got = self.link.read(1)
        if got != b"r":
            more = b""
            for _ in range(8):
                try:
                    more += self.link.read(1, timeout=0.05)
                except TimeoutError:
                    break
            raise RuntimeError(f"bad reply to reset: the board sent {(got + more).hex(' ')} instead of 72 "
                               f"('r'); {self.stray} stray byte(s) were thrown away before this")

    # ---- traffic ----------------------------------------------------------------------------
    def run(self, session, limit=None, sync=True):
        """Send the values queued in the session, one at a time. Returns a note, or None if all went well.
        With sync False the link and flag reads are left for a later run: a batch of many small runs (a job)
        then does them once at the end."""
        if self.stale:
            self.load(session)
        sent, note, stalled = 0, None, False
        while session.queues and (limit is None or sent < limit):
            name = next(n for n in session.edge_names() if n in session.queues)
            value = session.queues[name].pop(0)
            if not session.queues[name]:
                del session.queues[name]
            cell, side = session.edge_cell(name)
            self.link.write(packet_frame(cell, side, value) + b"Q")
            sent += 1
            if not self._collect(session):
                note = f"the card is stalled after {sent} value(s); {sum(map(len, session.queues.values()))} left queued"
                stalled = True
                break
        if sync or stalled:
            if not stalled:                  # the board answers a link read only once it is idle
                session.grid.links = read_links(self.link, session)
            self._flags(session, wait=0.5 if stalled and self.limit else 0.0)
        return note

    def _collect(self, session):
        """Read outputs until the board says idle ('q'). False if it says it is still busy ('b')."""
        while True:
            tag = self.link.read(1)
            if tag == b"q":
                return True
            if tag == b"b":
                return False
            if tag != b"o":
                raise RuntimeError(f"bad reply from the board: {tag!r}")
            number, value, _history = self.link.read(3)
            (x, y), side = edge_to_cell(number)
            window = session.outputs.setdefault(f"{side}{x if side in 'NS' else y}", [])
            self.count += 1
            window.append([self.count, value])
            del window[:-OUT_KEPT]

    def run_pairs(self, session, edges, pairs, segment=64, fresh=True):
        """Send (earlier, later) pairs of byte values as bursts: for each pair the earlier value into
        edges[0] and the later into edges[1], `segment` pairs to a burst, then one Q for the whole burst.
        The board takes a packet in a few microseconds and the link takes 350 for it, so queues never build
        and nothing needs to wait for an answer between packets. `fresh` clears held values and traffic first
        (R) so the pairs do not meet leftovers of an earlier stream; the rules stay, and so do the board's
        links, which a job's scores do not depend on. Returns a note if the board stalled, else None."""
        if self.stale:
            self.load(session)
        elif fresh:
            self.reset()
        (c0, p0), (c1, p1) = (session.edge_cell(e) for e in edges)
        note = None
        for lo in range(0, len(pairs), segment):
            burst = b"".join(packet_frame(c0, p0, a & 255) + packet_frame(c1, p1, b & 255)
                             for a, b in pairs[lo:lo + segment])
            self.link.write(burst + b"Q")
            try:
                ok = self._collect(session)
            except TimeoutError:           # the board lost its place in a stalled burst: start it again
                self.stray += self.drain()
                self.stale = True
                note = "no answer from the board: it is probably stalled, the rules will be sent again"
                break
            if not ok:
                note = f"the card is stalled in pair {lo + 1} onwards"
                break
        if self.has_flags and self.limit:
            self._flags(session, wait=0.5 if note else 0.0)
        return note

    # ---- watchdog and flags ------------------------------------------------------------------
    def watchdog(self, limit, shift=None):
        shift = self.shift if shift is None else shift
        if not (0 <= limit <= 3 and 0 <= shift <= 15):
            raise ValueError("the card's watchdog is 0 (off) to 3 laps, with a visit every 2**0 to 2**15 clocks")
        if not self.has_flags:
            if limit:
                raise ValueError("this bitstream has no watchdog: build it with WATCH=1 fpga/build_tang.sh pair "
                                 "and load that")
            return
        self.limit, self.shift = limit, shift
        self.link.write(bytes([ord("D"), limit, shift]))

    def flags(self):
        """The cells the board has flagged as blocked, as [(x, y)]."""
        if not self.has_flags:
            return []
        self.link.write(b"F")
        if self.link.read(1) != b"f":
            raise RuntimeError("bad reply to the flag read")
        lo, hi = self.link.read(2)
        bits = lo | hi << 8
        return [(i % W, i // W) for i in range(W * H) if bits >> i & 1]

    def _flags(self, session, wait=0.0):
        """Show the board's flags as errors in the session (code E_HELD; the card does not say which sides)."""
        end = time.time() + wait
        cells = self.flags()
        while not cells and time.time() < end:
            time.sleep(0.02)
            cells = self.flags()
        have = {c for _, code, c, _ in session.grid.errors if code == E_HELD}
        for cell in cells:
            if cell not in have:
                session.grid.errors.append((self.count, E_HELD, cell, ""))

    def clear_flags(self):
        if self.has_flags:
            self.link.write(b"X")

    def status(self, session):
        n = len(linked_entries(session))
        return (f"card {W}x{H}, {'rules to be sent' if self.stale else 'rules loaded'}, watchdog "
                f"{'not in this build' if not self.has_flags else 'off' if not self.limit else f'{self.limit} laps, 2**{self.shift} clocks a visit'}, "
                f"{n} linked rule(s), {len(session.grid.links)} link(s) learned"
                + (f", {self.stray} stray byte(s) thrown away" if self.stray else ""))
