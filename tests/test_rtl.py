"""The Verilog cell must behave like the Python simulator, packet for packet.

Needs iverilog. Without it these tests are reported as skipped, not passed.
"""
import random
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from sim import Grid, PORTS, ANY

ROOT = Path(__file__).resolve().parent.parent
OPS = ("pass", "add", "sub", "and", "or", "xor", "ge")
CODES = PORTS + ("-",)


def random_rule(rng):
    use_held = rng.random() < 0.4
    k = rng.randrange(256)
    return dict(
        op=rng.choice(OPS), k="held" if use_held else k,
        out=tuple(p for p in PORTS if rng.random() < 0.4),
        store=rng.choice((None, "in", "out", k)),
        mark=rng.choice(("own", "keep"))), k


def word(rule, k):
    bits = 1 << 19 | OPS.index(rule["op"]) << 16 | (rule["k"] == "held") << 15
    bits |= sum(1 << PORTS.index(p) for p in rule["out"]) << 11
    bits |= {None: 0, "in": 1, "out": 2}.get(rule["store"], 3) << 9
    return bits | (rule["mark"] == "keep") << 8 | k


def build(hist, rng):
    """A random cell, as (config lines, Python rules)."""
    cfg, rules = [], {}

    def add(addr, port, history):
        if rng.random() < 0.15:
            cfg.append((0, addr, 0, 0))  # no rule here
            return
        rule, k = random_rule(rng)
        cfg.append((0, addr, word(rule, k), 0))
        rules[(port, history)] = rule

    for i, port in enumerate(PORTS):
        if hist == 0:
            add(i, port, ANY)
        elif hist == 1:
            for j, code in enumerate(CODES):
                add(i << 3 | j, port, code)
        else:
            match = rng.randrange(5)
            cfg.append((0, 32 | i, match, 0))
            # rule 0 is the default, rule 1 is used on a match
            default, matched = {}, {}
            for which, store in ((0, ANY), (1, CODES[match])):
                rule, k = random_rule(rng)
                cfg.append((0, i << 1 | which, word(rule, k), 0))
                rules[(port, store)] = rule
    return cfg, rules


@unittest.skipUnless(shutil.which("iverilog"), "iverilog not installed")
class RtlMatchesSimulator(unittest.TestCase):
    def check(self, hist, seed):
        rng = random.Random(seed)
        cfg, rules = build(hist, rng)
        # A 3 x 3 grid with the cell under test in the middle: whatever it
        # sends reaches a neighbour, which records the history it was given.
        g = Grid(3, 3, mode="none" if hist == 0 else "path")
        for (port, history), rule in rules.items():
            g.set_rule((1, 1), port, history, **rule)

        packets, expected = [], []
        for _ in range(200):
            port = rng.randrange(4)
            value = rng.randrange(256)
            history = rng.randrange(5)
            packets.append((1, port, value, history))
            g.pending = [((1, 1), PORTS[port], CODES[history], value)]
            g.step()
            sent = g.pending
            g.pending = []
            mask = 0
            for cell, came_on, _, _ in sent:
                out = {(1, 0): 0, (2, 1): 1, (1, 2): 2, (0, 1): 3}[cell]
                mask |= 1 << out
            data = sent[0][3] if sent else 0
            mark = CODES.index(sent[0][2]) if sent and hist else 0
            expected.append(f"OUT {mask:x} {data:02x} {mark:x}")

        with tempfile.TemporaryDirectory() as tmp:
            cmds = Path(tmp, "cmds.txt")
            cmds.write_text("".join(
                f"{a:x} {b:x} {c:x} {d:x}\n" for a, b, c, d in cfg + packets))
            exe = Path(tmp, "tb")
            subprocess.run(
                ["iverilog", "-g2012", f"-Ptb.HIST={hist}", "-o", str(exe),
                 str(ROOT / "fpga/aether_cell.v"),
                 str(ROOT / "tests/rtl/tb_cell.v")], check=True)
            run = subprocess.run(["vvp", str(exe), f"+cmds={cmds}"],
                                 check=True, capture_output=True, text=True)
        got = [l for l in run.stdout.splitlines() if l.startswith("OUT")]
        self.assertEqual(got, expected, f"HIST={hist} seed={seed}")

    def test_no_history(self):
        for seed in range(10):
            self.check(0, seed)

    def test_full_table(self):
        for seed in range(10):
            self.check(1, seed)

    def test_match(self):
        for seed in range(10):
            self.check(2, seed)


if __name__ == "__main__":
    unittest.main()
