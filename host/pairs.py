"""Where-and-when jobs on the pair board, compared with the simulator.

Build and load first:   fpga/build_tang.sh pair
                        openFPGALoader -b tangnano20k fpga/build/aether_pair_board.fs
Then from the repo root:
    python3 -m host.pairs                       all the jobs, then a speed test
    python3 -m host.pairs --setup aether_setup.json --send N1=10 W1=4
                                                a setup saved from the front end
Values are sent one at a time, in the order given, each after the grid is quiet.
"""
import argparse
import json
import sys

from host.aether_host import (SerialLink, find_port, load_frames, packet_frame,
                              pair_config, entry_address, edge_to_cell,
                              run_jobs, W, H)
from host.traffic import run_one, edge
from sim import Grid
from vm.examples import EXAMPLES
from vm.session import Session

CLOCK_HZ = 27_000_000
PAIRS = 1000
PERIODS = (16, 6, 4, 3, 2)

# (name, example, values to send in order)
JOBS = [
    ("where and when, N first", "where and when", "N1=10 W1=5"),
    ("where and when, W first", "where and when", "W1=5 N1=10"),
    ("turn by sign, positive", "turn by sign", "N1=9 W1=4"),
    ("turn by sign, zero", "turn by sign", "N1=4 W1=4"),
    ("turn by sign, negative", "turn by sign", "W1=9 N1=4"),
    ("queue, N ahead", "pipeline queue", "N1=10 N1=20 N1=30 W1=1 W1=2 W1=3"),
    ("queue, W ahead", "pipeline queue", "W1=1 W1=2 N1=10 N1=20"),
    ("wait for both, N first", "wait for both", "N1=10 W1=5"),
    ("wait for both, W first", "wait for both", "W1=5 N1=10"),
    ("held value", "held value (can run with 0)", "W1=5 N1=10 W1=5"),
    ("shared road", "shared road", "N0=1 W0=2 N0=3"),
    ("running total", "running total", "W2=1 W2=2 W2=3 W2=250"),
    ("link, third meeting turns", "learning link", "N1=9 W1=4 " * 3),
    ("link, leans the other way", "learning link", "N1=4 W1=9 " * 3),
    ("link, fades and returns", "learning link",
     "N1=9 W1=4 " * 3 + "E1=8 S1=1 " * 6 + "N1=9 W1=4 " * 2),
    ("two levels of links", "two levels",
     "N1=9 W1=4 " * 3 + "N2=8 E2=1 " * 3 + "N1=9 W1=4 N2=8 E2=1 " * 2),
]


def board_session(setup):
    """The setup as a Session with the board's queue depth."""
    s = Session()
    s.load(dict(setup, depth=8))
    s.forget()   # loading rules into the board starts its links fresh too
    if (s.grid.width, s.grid.height) != (W, H):
        raise ValueError("set the front end to 4 x 4: the edges must match the board's")
    problems = s.board_check()
    if problems:
        raise ValueError("; ".join(problems))
    return s


def parse_sends(text):
    sends = []
    for item in text.split():
        name, _, value = item.partition("=")
        sends.append((name.upper(), int(value)))
    return sends


def simulate(session, sends):
    session.reset()
    for name, value in sends:
        session.queue(name, [value])
        if not session.run():
            raise ValueError("these rules loop for ever")
    return {name: [v for _, v in got] for name, got in session.outputs.items()}


def run_board(link, session, sends):
    link.write(b"R")
    if link.read(1) != b"r":
        raise RuntimeError("bad reply to reset")
    outputs = {}
    for name, value in sends:
        cell, side = session.edge_cell(name)
        link.write(packet_frame(cell, side, value & 0xFF) + b"Q")
        while True:
            tag = link.read(1)
            if tag == b"q":
                break
            if tag != b"o":
                raise RuntimeError(f"board busy or bad reply: {tag!r}")
            number, v, _history = link.read(3)
            (x, y), out_side = edge_to_cell(number)
            index = x if out_side in "NS" else y
            outputs.setdefault(f"{out_side}{index}", []).append(v)
    return outputs


def linked_entries(session):
    """[(cell number, entry address, link key)] for every linked rule."""
    return [(cell[1] * W + cell[0], entry_address(table, key), (cell, key))
            for cell, table in sorted(session.grid.rules.items())
            for key, rule in sorted(table.items()) if rule.link]


def read_links(link, session):
    """What the board has learned, in the simulator's form."""
    learned = {}
    for cell, address, key in linked_entries(session):
        link.write(bytes([ord("L"), cell, address]))
        reply = link.read(4)
        if reply[:1] != b"l":
            raise RuntimeError(f"bad reply to a link read: {reply!r}")
        strength, lean, passed = reply[1:]
        if strength:
            learned[key] = (strength, lean - 16 if lean > 7 else lean, passed)
    return learned


def show_links(learned):
    return "  ".join(f"{x},{y} {'>'.join(port)} {s}/{lean:+}"
                     for ((x, y), (port, _)), (s, lean, _p) in sorted(learned.items()))


def identify(link):
    link.write(b"I")
    reply = link.read(4)
    if reply != bytes([ord("A"), ord("L"), W, H]):
        raise RuntimeError("not the pair board with links: rebuild with "
                           f"'fpga/build_tang.sh pair' and load it ({reply!r})")


def show(outputs):
    return "  ".join(f"{k}:{' '.join(str(v - 256 if v > 127 else v) for v in vs)}"
                     for k, vs in sorted(outputs.items())) or "nothing"


def run_pair_jobs(link, jobs=JOBS):
    failures = 0
    for name, example, text in jobs:
        session = board_session(EXAMPLES[example])
        link.write(load_frames(session.grid, pair_config))
        sends = parse_sends(text)
        expected = simulate(session, sends)
        board = run_board(link, session, sends)
        learned = read_links(link, session)
        ok = board == expected and learned == session.grid.links
        failures += not ok
        verdict = "matches simulator" if ok else "DIFFERS FROM SIMULATOR"
        if linked_entries(session):
            print(f"{name:26} {verdict}; links: {show_links(learned)}")
        else:
            print(f"{name:26} {show(board):28} {verdict}")
    return failures


def speed_layout():
    """One cell, N minus W, both results leaving the grid at once."""
    g = Grid(depth=8)
    g.set_rule((0, 0), "NW", op="sub", out=("N", "W"))
    g.set_rule((0, 0), "WN", op="sub", out=("N", "W"), swap=True)
    sources = [((0, 0), "N", 9, edge((0, 0), "N")),
               ((0, 0), "W", 4, edge((0, 0), "W"))]
    return g, sources


def run_speed(link, count=PAIRS, periods=PERIODS):
    grid, sources = speed_layout()
    link.write(load_frames(grid, pair_config))
    print(f"\nspeed: one cell, {count} pairs, two copies of each answer")
    print("  period  clocks  answers  million pairs/s at 27 MHz")
    results, bad = {}, 0
    for period in periods:
        r = run_one(link, sources, period, count)
        good = r["total"] == 2 * count
        bad += not good
        results[period] = r
        rate = count / r["clocks"] * CLOCK_HZ / 1e6
        print(f"  {period:6}  {r['clocks']:6}  {r['total']:7}  {rate:.2f}"
              f"{'' if good else '  WRONG: answers missing'}")
    return results, bad


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="default: find the Tang by its USB name")
    ap.add_argument("--setup", help="a setup saved from the front end")
    ap.add_argument("--send", nargs="+", default=[], metavar="EDGE=VALUE")
    args = ap.parse_args()
    port = args.port or find_port()
    if not port:
        sys.exit("Tang serial port not found (or more than one); use --port")
    try:
        if args.setup:
            with open(args.setup) as f:
                session = board_session(json.load(f))
            sends = parse_sends(" ".join(args.send))
            if not sends:
                sys.exit("nothing to send: add --send N1=10 W1=4")
            expected = simulate(session, sends)
        link = SerialLink(port)
        print("port:", port)
        identify(link)
        if args.setup:
            link.write(load_frames(session.grid, pair_config))
            board = run_board(link, session, sends)
            learned = read_links(link, session)
            print("board:    ", show(board), " ", show_links(learned))
            print("simulator:", show(expected), " ", show_links(session.grid.links))
            same = board == expected and learned == session.grid.links
            print("SAME" if same else "DIFFERENT")
            sys.exit(0 if same else 1)
        failures = run_pair_jobs(link)
        print("\nfirst board's order jobs, on the pair cell:")
        failures += run_jobs(link, config=pair_config, kind=b"L")
        _, bad = run_speed(link)
        failures += bad
    except (OSError, ValueError, RuntimeError) as err:
        sys.exit(f"{port}: {err}")
    print("\nALL PASS" if not failures else f"\n{failures} failure(s)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
