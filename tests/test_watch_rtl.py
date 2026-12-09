"""The scanner watchdog in hardware (needs iverilog): the module alone, then on the board."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from host.aether_host import load_frames, packet_frame
from host.aether_host import pair_config
from sim import Grid
from tests.test_board import SimLink, play

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(shutil.which("iverilog"), "iverilog not installed")
class WatchModuleTests(unittest.TestCase):
    def test_module_testbench_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = str(Path(tmp, "tb"))
            subprocess.run(["iverilog", "-g2012", "-o", exe, str(ROOT / "fpga/aether_watch.v"),
                            str(ROOT / "tests/rtl/tb_watch.v")], check=True)
            out = subprocess.run(["vvp", exe], check=True, capture_output=True, text=True).stdout
        self.assertIn("ALL PASS", out)


def stalled_job(packets):
    grid = Grid(4, 4)
    for pair in ("NW", "WN"):
        grid.set_rule((0, 0), pair, op="add", k=0, out=("E",))
    link = SimLink()
    link.send(b"I")
    link.wait_identify()
    link.send(load_frames(grid, pair_config) + b"R")
    link.wait_reply()
    link.send(bytes([ord("D"), 1, 0]))          # flag after 1 lap, one visit per clock
    for _ in range(packets):
        link.send(packet_frame((0, 0), "N", 5))
    link.send(b"Q")
    link.wait_reply()
    link.send(b"F")
    link.wait_reply()
    return link


@unittest.skipUnless(shutil.which("iverilog"), "iverilog not installed")
class WatchBoardTests(unittest.TestCase):
    def flags(self, packets, watch=1):
        data = play(stalled_job(packets), pair=1, watch=watch)
        i = data.index(b"f")
        return data[i + 1] | (data[i + 2] << 8)

    def test_a_starved_cell_is_flagged(self):
        # nine values on one side of a pair: the queue holds eight, the ninth waits for ever
        self.assertEqual(self.flags(9), 1)

    def test_no_flag_when_nothing_is_stuck(self):
        self.assertEqual(self.flags(3), 0)

    def test_watchdog_off_in_the_build_without_it(self):
        self.assertEqual(self.flags(9, watch=0), 0)


if __name__ == "__main__":
    unittest.main()
