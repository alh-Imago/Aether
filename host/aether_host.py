"""Run jobs on the Aether board and compare with the simulator.

From the repo root, after loading the bitstream:
    python3 -m host.aether_host            (finds the Tang's serial port)
    python3 -m host.aether_host --port /dev/ttyUSB2
Uses only the Python standard library (Linux).
"""
import argparse
import glob
import os
import select
import sys
import termios
import time
from dataclasses import replace

from sim import Grid, PORTS, ANY
from sim.grid import OPPOSITE
from sim.jobs import (FROM, JOIN, shared_link, separate_links, long_link)

W, H = 4, 4
CODES = PORTS + ("-",)
OPS = ("pass", "add", "sub", "and", "or", "xor", "ge")


# ---- turning simulator rules into cell config ----------------------------
def rule_word(rule):
    if rule.link:
        raise ValueError("the match cell has no weighted links")
    if rule.turn:
        raise ValueError("the match cell cannot turn outputs by sign")
    if rule.out == "opposite":
        raise ValueError("resolve 'opposite' to a side first")
    k = rule.k
    if rule.store is None:
        store = 0
    elif rule.store == "in":
        store = 1
    elif rule.store == "out":
        store = 2
    else:
        store = 3
        if k == "held":
            k = rule.store
        elif k != rule.store:
            # pass ignores its operand, so the byte is free for the store
            if rule.op != "pass":
                raise ValueError("a rule has one constant: k and store differ")
            k = rule.store
    held = rule.k == "held"
    constant = 0 if k == "held" else k & 0xFF
    word = 1 << 19 | OPS.index(rule.op) << 16 | held << 15
    word |= sum(1 << PORTS.index(p) for p in rule.out) << 11
    return word | store << 9 | (rule.mark == "keep") << 8 | constant


def cell_config(table):
    """{(port, history): Rule} -> [(address, word)] for a match cell.

    A match cell has one specific history per port plus a default. With two
    specific histories and no ANY rule, the second one becomes the default,
    so it also catches histories the simulator would drop.
    """
    if any(len(port) > 1 for port, _ in table):
        raise ValueError("the match cell has no pair rules")
    table = {(port, h): (replace(r, out=(OPPOSITE[port],))
                         if r.out == "opposite" else r)
             for (port, h), r in table.items()}
    writes = []
    for p, port in enumerate(PORTS):
        specific = sorted((CODES.index(h), r) for (q, h), r in table.items()
                          if q == port and h != ANY)
        default = table.get((port, ANY))
        if len(specific) + (default is not None) > 2:
            raise ValueError(f"port {port}: more rules than a match cell holds")
        match, matched = 7, None
        if specific:
            match, matched = specific[0]
            if len(specific) == 2:
                default = specific[1][1]
        writes.append((32 | p, match))
        writes.append((p << 1, rule_word(default) if default else 0))
        writes.append((p << 1 | 1, rule_word(matched) if matched else 0))
    return writes


def pair_groups(table):
    """Which sides are paired and in which of the two groups, as one byte pair."""
    pairs = [port for port, _ in table if len(port) == 2]
    groups = []   # sets of sides joined by any pair rule
    for pair in pairs:
        joined = set(pair)
        for group in [g for g in groups if g & joined]:
            joined |= group
            groups.remove(group)
        groups.append(joined)
    paired = group_bits = 0
    for number, group in enumerate(sorted(groups, key=sorted)):
        for a in group:
            for b in group:
                if a != b and a + b not in pairs and b + a not in pairs:
                    raise ValueError(
                        f"sides {a} and {b} share a partner but have no rule "
                        "with each other: the board cannot tell which is older")
            paired |= 1 << PORTS.index(a)
            group_bits |= number << PORTS.index(a)
    return paired | group_bits << 4


def pair_word(rule, sides):
    """A rule for the pair cell; `sides` are the input side(s) of its entry."""
    out = (tuple(OPPOSITE[s] for s in sides) if rule.out == "opposite"
           else rule.out)
    word = rule_word(replace(rule, out=out, turn=False, link=0, fade=0))
    return word | rule.swap << 20 | rule.turn << 21


def side_rules(table, port):
    """The keys the pair cell holds for a one-input side, as
    (history code to match, key of the matched rule, key of the other rule)."""
    specific = sorted((CODES.index(h), (q, h)) for q, h in table
                      if q == port and h != ANY)
    default = (port, ANY) if (port, ANY) in table else None
    if len(specific) + (default is not None) > 2:
        raise ValueError(f"side {port}: more history rules than the cell holds")
    match, matched = 7, None
    if specific:
        match, matched = specific[0]
        if len(specific) == 2:
            default = specific[1][1]
    return match, matched, default


def entry_address(table, key):
    """Where the pair cell keeps the rule `key`, and so its learned link."""
    port, _ = key
    if len(port) == 2:
        return PORTS.index(port[0]) << 2 | PORTS.index(port[1])
    p = PORTS.index(port)
    return 16 + p if side_rules(table, port)[1] == key else p << 2 | p


def link_word(rule):
    return rule.link | rule.fade << 3


def pair_config(table):
    """{(port, history): Rule} -> [(address, word)] for a pair cell.

    Writing a linked entry also makes the cell forget what it had learned.
    """
    pairing = pair_groups(table)
    writes = []

    def entry(address, rule, sides):
        writes.append((address, pair_word(rule, sides) if rule else 0))
        writes.append((64 + address, link_word(rule) if rule else 0))

    for a, first in enumerate(PORTS):
        for b, second in enumerate(PORTS):
            if a != b:
                entry(a << 2 | b, table.get((first + second, ANY)), (first, second))
    for p, port in enumerate(PORTS):
        match, matched, default = side_rules(table, port)
        default, matched = table.get(default), table.get(matched)
        entry(p << 2 | p, default, port)
        entry(16 + p, matched or default, port)
        writes.append((32 | p, match))
    writes.append((36, pairing))
    return writes


def load_frames(grid, config=cell_config):
    """Write every slot of every cell, used or not."""
    if grid.mode == "state" or grid.width > W or grid.height > H:
        raise ValueError("job does not fit the board")
    out = bytearray()
    for y in range(H):
        for x in range(W):
            for addr, data in config(grid.rules.get((x, y), {})):
                out += bytes([ord("C"), y * W + x, addr]) + data.to_bytes(3, "big")
    return bytes(out)


def packet_frame(cell, port, value):
    return bytes([ord("P"), cell[1] * W + cell[0], PORTS.index(port), value])


def edge_to_cell(edge):
    if edge < W:
        return (edge, 0), "N"
    if edge < W + H:
        return (W - 1, edge - W), "E"
    if edge < 2 * W + H:
        return (edge - W - H, H - 1), "S"
    return (0, edge - 2 * W - H), "W"


# ---- jobs ----------------------------------------------------------------
JOBS = [
    ("order, shared link, history", shared_link("path"), (1, 1)),
    ("order, shared link, no history", shared_link("none"), (1, 1)),
    ("order, separate links", separate_links(), (1, 1)),
    ("order, one relay, relays keep", long_link(1), JOIN),
    ("order, one relay, overwritten", long_link(1, mark="own"), JOIN),
]


def simulate(grid, at, order, value=42):
    grid.reset()
    for source in order:
        grid.inject(at, FROM[source], value)
        grid.run()
    return [(cell, port, v) for _, cell, port, v in grid.outputs]


# ---- the link --------------------------------------------------------------
class SerialLink:
    def __init__(self, path):
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY)
        attr = termios.tcgetattr(self.fd)
        attr[0] = attr[1] = attr[3] = 0                    # raw
        attr[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        attr[4] = attr[5] = termios.B115200
        termios.tcsetattr(self.fd, termios.TCSANOW, attr)
        termios.tcflush(self.fd, termios.TCIOFLUSH)
        # Throw away anything still arriving from before we opened the port.
        end = time.time() + 1.0
        while time.time() < end and select.select([self.fd], [], [], 0.2)[0]:
            os.read(self.fd, 256)

    def write(self, data):
        while data:
            data = data[os.write(self.fd, data):]
        termios.tcdrain(self.fd)

    def read(self, n, timeout=2.0):
        got, end = b"", time.time() + timeout
        while len(got) < n:
            if not select.select([self.fd], [], [], max(0, end - time.time()))[0]:
                raise TimeoutError("no answer from the board")
            got += os.read(self.fd, n - len(got))
        return got


def find_port(by_id="/dev/serial/by-id"):
    """The Tang's serial link is the second interface of its SIPEED debugger."""
    found = sorted(glob.glob(os.path.join(by_id, "*SIPEED*-if01-*")))
    return found[0] if len(found) == 1 else None


def run_on_board(link, at, order, value=42):
    link.write(b"R")
    if link.read(1) != b"r":
        raise RuntimeError("bad reply to reset")
    outputs = []
    for source in order:
        link.write(packet_frame(at, FROM[source], value) + b"Q")
        while True:
            tag = link.read(1)
            if tag == b"q":
                break
            if tag != b"o":
                raise RuntimeError(f"board busy or bad reply: {tag!r}")
            edge, v, _history = link.read(3)
            outputs.append((*edge_to_cell(edge), v))
    return outputs


def run_jobs(link, config=cell_config, kind=b"E"):
    link.write(b"I")
    reply = link.read(4)
    if reply != b"A" + kind + bytes([W, H]):
        raise RuntimeError(f"not an Aether board: {reply!r}")
    failures = 0
    for name, grid, at in JOBS:
        link.write(load_frames(grid, config))
        results = {}
        ok = True
        for order in ("AB", "BA"):
            board = run_on_board(link, at, order)
            ok &= board == simulate(grid, at, order)
            results[order] = [v for _, _, v in board]
        failures += not ok
        print(f"{name:32} AB {results['AB']}  BA {results['BA']}  "
              f"{'matches simulator' if ok else 'DIFFERS FROM SIMULATOR'}")
    return failures


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", help="default: find the Tang by its USB name")
    args = ap.parse_args()
    args.port = args.port or find_port()
    if not args.port:
        sys.exit("Tang serial port not found (or more than one); use --port")
    print("port:", args.port)
    try:
        failures = run_jobs(SerialLink(args.port))
    except (OSError, RuntimeError) as err:
        print(f"{args.port}: {err}")
        print("serial ports seen:", ", ".join(glob.glob("/dev/ttyUSB*")) or "none")
        sys.exit(2)
    print("ALL PASS" if not failures else f"{failures} job(s) failed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
