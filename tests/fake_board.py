"""A stand-in for the pair board that speaks its serial protocol (see fpga/aether_board.v) but works the
grid with the simulator. It checks the host side: framing, ordering, what gets sent and when. It does not
check the board's logic; the RTL tests (tests/test_board.py) do that against the real Verilog.
The rules are taken from `source`, a Session, when a load (C frames then R) arrives.
"""
import copy

from host.pairs import H, W, linked_entries

ARGS = {"C": 5, "P": 3, "L": 2, "D": 2}


class FakeBoard:
    def __init__(self, source, watch=True):
        self.watch = watch               # False: a build from before the watchdog commands
        self.source, self.grid = source, None
        self.inbuf, self.outbuf = b"", b""
        self.loads = self.config_frames = 0
        self.limit = self.shift = 0
        self.flagged = set()
        self.sent = []                       # every command byte, in order

    def write(self, data):
        self.inbuf += data
        while self.inbuf:
            cmd = chr(self.inbuf[0])
            if cmd in "DFX" and not self.watch:
                cmd = "?"                    # an old build does not know these: ignores the byte, says nothing
            need = 1 + ARGS.get(cmd, 0)
            if len(self.inbuf) < need:
                return
            args, self.inbuf = self.inbuf[1:need], self.inbuf[need:]
            self.sent.append(cmd)
            getattr(self, "do_" + cmd, lambda _: None)(args)

    def read(self, n, timeout=2.0):
        if len(self.outbuf) < n:
            raise TimeoutError("no answer from the board")
        got, self.outbuf = self.outbuf[:n], self.outbuf[n:]
        return got

    def do_I(self, _):
        self.outbuf += bytes([ord("A"), ord("L"), W, H])

    def do_C(self, _):
        self.config_frames += 1

    def do_R(self, _):
        if self.config_frames or self.grid is None:
            self.grid = copy.deepcopy(self.source.grid)
            self.grid.links = {}
            self.loads += 1
        self.config_frames = 0
        self.grid.reset()
        self.flagged = set()
        self.outbuf += b"r"

    def do_P(self, args):
        cell, port, value = args
        self.grid.inject((cell % W, cell // W), "NESW"[port], value)
        self.settle()            # the grid is far faster than the link: it is quiet before the next packet

    def settle(self):
        try:
            self.grid.run(1000)
        except RuntimeError:     # the simulator raises on a stall; the board just stays busy
            pass

    def do_Q(self, _):
        self.settle()
        for _, (x, y), side, value in self.grid.outputs:
            number = {"N": x, "E": W + y, "S": W + H + x, "W": 2 * W + H + y}[side]
            self.outbuf += bytes([ord("o"), number, value, 4])
        self.grid.outputs = []
        if self.grid.deadlocked:
            if self.limit:
                self.flagged |= {cell for cell, queues in self.grid.waiting.items() if any(queues.values())}
            self.outbuf += b"b"
        else:
            self.outbuf += b"q"

    def do_L(self, args):
        cell, address = args
        for c, a, key in linked_entries(self.source):
            if (c, a) == (cell, address):
                strength, lean, passed = self.grid.links.get(key, (0, 0, 0))
                self.outbuf += bytes([ord("l"), strength, lean & 15, passed])
                return
        self.outbuf += bytes([ord("l"), 0, 0, 0])

    def do_D(self, args):
        self.limit, self.shift = args[0] & 3, args[1] & 15

    def do_F(self, _):
        bits = sum(1 << (y * W + x) for x, y in self.flagged)
        self.outbuf += bytes([ord("f"), bits & 255, bits >> 8])

    def do_X(self, _):
        self.flagged = set()
