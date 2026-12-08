"""Traffic test: two streams over one shared road, or over two separate rows.

From the repo root, with the board design loaded:
    python3 -m host.traffic
The packets are made and counted on the chip, so the UART does not limit it.
"""
import argparse
import sys

from host.aether_host import (SerialLink, find_port, load_frames, W, H)
from sim import Grid, PORTS

COUNT = 1000                      # packets per source
PERIODS = (32, 8, 5, 4, 3, 2)     # clocks between packets, per source
A_VALUE, B_VALUE = 1, 2


def shared_road():
    """A (north) and B (west) join at (0,0), share 4 cells, split by history."""
    g = Grid(mode="path")
    g.set_rule((0, 0), "N", out=("E",))
    g.set_rule((0, 0), "W", out=("E",))
    for x in (1, 2):
        g.set_rule((x, 0), "W", out=("E",), mark="keep")
    g.set_rule((3, 0), "W", "N", out=("E",))
    g.set_rule((3, 0), "W", "W", out=("N",))
    sources = [((0, 0), "N", A_VALUE, edge((3, 0), "E")),
               ((0, 0), "W", B_VALUE, edge((3, 0), "N"))]
    return g, sources


def separate_rows():
    """No history: A has row 0 to itself, B has row 2."""
    g = Grid(mode="none")
    for y in (0, 2):
        for x in range(4):
            g.set_rule((x, y), "W", out=("E",))
    sources = [((0, 0), "W", A_VALUE, edge((3, 0), "E")),
               ((0, 2), "W", B_VALUE, edge((3, 2), "E"))]
    return g, sources


def edge(cell, port):
    x, y = cell
    return {"N": x, "E": W + y, "S": W + H + x, "W": 2 * W + H + y}[port]


LAYOUTS = (("shared road, history", shared_road),
           ("separate rows", separate_rows))


def source_frame(channel, source, period, count):
    cell, port, value, exit_edge = source
    return (bytes([ord("G"), channel, cell[1] * W + cell[0],
                   PORTS.index(port), value])
            + period.to_bytes(2, "big") + count.to_bytes(2, "big")
            + bytes([exit_edge]))


def run_one(link, sources, period, count=COUNT):
    link.write(b"R")
    if link.read(1) != b"r":
        raise RuntimeError("bad reply to reset")
    for channel, source in enumerate(sources):
        link.write(source_frame(channel, source, period, count))
    link.write(b"TQ")
    if link.read(1, timeout=5) != b"q":
        raise RuntimeError("the run did not finish (board busy)")
    link.write(b"S")
    r = link.read(16)
    if r[:1] != b"s":
        raise RuntimeError(f"bad statistics reply: {r!r}")

    def number(a, b):
        return int.from_bytes(r[a:b], "big")

    return dict(clocks=number(1, 4), done=(number(4, 7), number(7, 10)),
                ok=(number(10, 12), number(12, 14)), total=number(14, 16))


def run_all(link, count=COUNT, periods=PERIODS):
    results, bad = {}, 0
    for name, build in LAYOUTS:
        grid, sources = build()
        link.write(load_frames(grid))
        print(f"\n{name}: {len(grid.rules)} cells, {count} packets per source")
        print("  period  clocks  A done  B done  delivered")
        for period in periods:
            r = run_one(link, sources, period, count)
            good = r["ok"] == (count, count) and r["total"] == 2 * count
            bad += not good
            results[name, period] = r
            print(f"  {period:6}  {r['clocks']:6}  {r['done'][0]:6}  "
                  f"{r['done'][1]:6}  "
                  f"{'all correct' if good else 'WRONG ' + str(r)}")
    return results, bad


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", help="default: find the Tang by its USB name")
    port = ap.parse_args().port or find_port()
    if not port:
        sys.exit("Tang serial port not found (or more than one); use --port")
    try:
        _, bad = run_all(SerialLink(port))
    except (OSError, RuntimeError) as err:
        sys.exit(f"{port}: {err}")
    print("\nALL DELIVERED" if not bad else f"\n{bad} run(s) wrong")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
