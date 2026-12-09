"""The pair cell must behave like the Python simulator, packet for packet.

Random rule sets, random traffic into one cell. Where the simulator holds a
packet because a queue is full (it waits, the default), the hardware must
refuse it (the sender waits).
Needs iverilog; reported as skipped without it.
"""
import random
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from host.aether_host import pair_config, pair_groups, entry_address
from sim import Grid, PORTS, ANY

ROOT = Path(__file__).resolve().parent.parent
OPS = ("pass", "add", "sub", "and", "or", "xor", "ge")
CODES = PORTS + ("-",)
NEIGHBOUR = {(1, 0): 0, (2, 1): 1, (1, 2): 2, (0, 1): 3}
# how the four sides can be split: each tuple is a group that pairs up
SHAPES = ((), ("NW",), ("NE", "SW"), ("NS", "EW"), ("NSW",), ("NESW",), ("ES",))


def random_rule(rng):
    k = "held" if rng.random() < 0.3 else rng.randrange(256)
    store = rng.choice((None, "in", "out", "number"))
    if store == "number":
        store = rng.randrange(256) if k == "held" else k
    out = ("opposite" if rng.random() < 0.4
           else tuple(p for p in PORTS if rng.random() < 0.4))
    rule = dict(op=rng.choice(OPS), k=k, out=out, store=store,
                mark=rng.choice(("own", "keep")), turn=rng.random() < 0.5)
    if rng.random() < 0.5:   # a weighted link instead
        rule.update(turn=False, link=rng.randrange(1, 8),
                    fade=rng.choice((0, 1, 2, 3, 5, 15)))
    return rule


def random_cell(rng, grid, shape):
    paired = set("".join(shape))
    for group in shape:
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                orders = rng.choice(((a + b,), (b + a,), (a + b, b + a), (a + b, b + a)))
                for order in orders:
                    rule = random_rule(rng)
                    rule.pop("k")
                    grid.set_rule((1, 1), order, swap=rng.random() < 0.5, **rule)
    for port in PORTS:
        if port in paired:
            continue
        if rng.random() < 0.9:
            grid.set_rule((1, 1), port, **random_rule(rng))
        if rng.random() < 0.4:
            grid.set_rule((1, 1), port, rng.choice(CODES), **random_rule(rng))


def expect(grid, port, value, history):
    grid.pending = [((1, 1), PORTS[port], CODES[history], value)]
    grid.senders = []
    grid.step()
    sent, grid.pending, grid.senders = grid.pending, [], []
    if grid.deadlocked:   # the simulator held the packet: the sender must wait
        return "WAIT"
    mask = 0
    for cell, *_ in sent:
        mask |= 1 << NEIGHBOUR[cell]
    data = sent[0][3] if sent else 0
    mark = CODES.index(sent[0][2]) if sent else 0
    return f"OUT {mask:x} {data:02x} {mark:x}"


def learned(grid):
    """The commands to read every linked entry, and what they should print."""
    lines, expected = [], []
    table = grid.rules.get((1, 1), {})
    for key, rule in sorted(table.items()):
        if rule.link:
            address = entry_address(table, key)
            strength, lean, passed = grid.links.get(((1, 1), key), (0, 0, 0))
            lines.append((3, address, 0, 0))
            expected.append(f"ST {address:02x} {strength:x} {lean & 15:x} {passed:x}")
    return lines, expected


@unittest.skipUnless(shutil.which("iverilog"), "iverilog not installed")
class PairCellMatchesSimulator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.exe = str(Path(cls.tmp.name, "tb"))
        subprocess.run(["iverilog", "-g2012", "-o", cls.exe,
                        str(ROOT / "fpga/aether_pair_cell.v"),
                        str(ROOT / "tests/rtl/tb_pair.v")], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def check(self, seed):
        rng = random.Random(seed)
        shape = SHAPES[seed % len(SHAPES)]
        g = Grid(3, 3, depth=8)
        random_cell(rng, g, shape)
        lines = [(0, a, w, 0) for a, w in pair_config(g.rules.get((1, 1), {}))]
        expected = []
        weights = [rng.choice((1, 1, 6)) for _ in PORTS]   # lets queues fill
        for n in range(400):
            if n % 23 == 22:
                reads, states = learned(g)
                lines += reads
                expected += states
            if n % 97 == 96:
                g.reset(keep_links=True)
                lines.append((2, 0, 0, 0))
            if n % 50 == 0:
                weights = [rng.choice((1, 1, 8)) for _ in PORTS]
            port = rng.choices(range(4), weights)[0]
            value, history = rng.randrange(256), rng.randrange(5)
            if rng.random() < 0.15:
                value = 0
            lines.append((1, port, value, history))
            expected.append(expect(g, port, value, history))
        cmds = Path(self.tmp.name, f"cmds{seed}.txt")
        cmds.write_text("".join(f"{a:x} {b:x} {c:x} {d:x}\n" for a, b, c, d in lines))
        run = subprocess.run(["vvp", self.exe, f"+cmds={cmds}"], check=True,
                             capture_output=True, text=True)
        got = [l for l in run.stdout.splitlines() if l.startswith(("OUT", "WAIT", "ST"))]
        self.assertEqual(got, expected, f"seed {seed}, shape {shape}")
        return expected

    def test_random_cells(self):
        seen = []
        for seed in range(140):
            seen += self.check(seed)
        self.assertIn("WAIT", seen)   # the full-queue case really was exercised
        self.assertGreater(len(set(seen)), 500)
        # links really did reach both extremes of strength and lean
        states = [line.split()[2:4] for line in seen if line.startswith("ST")]
        self.assertTrue({"0", "7"} <= {s for s, _ in states})
        self.assertTrue({"7", "8"} <= {lean for _, lean in states})


class PairGroupTests(unittest.TestCase):
    def table(self, *pairs):
        g = Grid(1, 1)
        for pair in pairs:
            g.set_rule((0, 0), pair)
        return g.rules[(0, 0)]

    def test_groups(self):
        self.assertEqual(pair_groups({}), 0)
        self.assertEqual(pair_groups(self.table("NW")), 0b0000_1001)
        # two groups: E+S is group 0 (sorted first), N+W is group 1
        self.assertEqual(pair_groups(self.table("WN", "ES")), 0b1001_1111)

    def test_shared_partner_is_refused(self):
        with self.assertRaises(ValueError):
            pair_groups(self.table("NW", "EW"))
        pair_groups(self.table("NW", "EW", "NE"))   # all three pair: fine


if __name__ == "__main__":
    unittest.main()
