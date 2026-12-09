"""The whole board design, driven through its UART pins in simulation.

Needs iverilog; reported as skipped without it.
"""
import contextlib
import io
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from host import aether_host as host
from sim import Grid

ROOT = Path(__file__).resolve().parent.parent


class SimLink:
    """Records a session, then plays it through iverilog in one go.

    Replies are not known while recording, so use script() and play().
    """

    def __init__(self):
        self.lines = []

    def send(self, data):
        self.lines += [f"0 {b:x}" for b in data]

    def wait_reply(self):
        self.lines.append("1 0")

    def wait_identify(self):
        self.lines.append("2 0")


def play(link, pair=0, watch=0):
    with tempfile.TemporaryDirectory() as tmp:
        cmds = Path(tmp, "cmds.txt")
        cmds.write_text("\n".join(link.lines) + "\n")
        exe = Path(tmp, "tb")
        subprocess.run(
            ["iverilog", "-g2012", f"-Ptb.PAIR={pair}", f"-Ptb.WATCH={watch}", "-o", str(exe)]
            + [str(ROOT / f) for f in ("fpga/uart.v", "fpga/aether_cell.v",
                                       "fpga/aether_pair_cell.v", "fpga/aether_watch.v",
                                       "fpga/aether_board.v",
                                       "tests/rtl/tb_board.v")], check=True)
        run = subprocess.run(["vvp", str(exe), f"+cmds={cmds}"], check=True,
                             capture_output=True, text=True)
    if "TIMEOUT" in run.stdout:
        raise AssertionError("simulation timed out")
    return bytes(int(l.split()[1], 16) for l in run.stdout.splitlines()
                 if l.startswith("RX"))


class Replay:
    """Feeds recorded board bytes back to the real host code."""

    def __init__(self, data):
        self.data = data

    def write(self, _):
        pass

    def read(self, n, timeout=0):
        if len(self.data) < n:
            raise TimeoutError("board sent too little")
        out, self.data = self.data[:n], self.data[n:]
        return out


class PortTests(unittest.TestCase):
    def test_finds_the_tang_serial_side(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("usb-Digilent_X-if00-port0",
                         "usb-SIPEED_USB_Debugger_1-if00-port0",
                         "usb-SIPEED_USB_Debugger_1-if01-port0"):
                Path(tmp, name).touch()
            self.assertTrue(host.find_port(tmp).endswith("1-if01-port0"))

    def test_nothing_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(host.find_port(tmp))


@unittest.skipUnless(shutil.which("iverilog"), "iverilog not installed")
class BoardTests(unittest.TestCase):
    def test_all_jobs_match_the_simulator(self):
        link = SimLink()
        link.send(b"I")
        link.wait_identify()
        for _, grid, at in host.JOBS:
            link.send(host.load_frames(grid))
            for order in ("AB", "BA"):
                link.send(b"R")
                link.wait_reply()
                for source in order:
                    link.send(host.packet_frame(at, host.FROM[source], 42) + b"Q")
                    link.wait_reply()
        replay = Replay(play(link))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(host.run_jobs(replay), 0)
        self.assertEqual(replay.data, b"")

    def test_endless_loop_reports_busy_and_reset_recovers(self):
        g = Grid(mode="none")
        g.set_rule((0, 0), "W", out=("E",))
        g.set_rule((1, 0), "W", out=("S",))
        g.set_rule((1, 1), "N", out=("W",))
        g.set_rule((0, 1), "E", out=("N",))
        g.set_rule((0, 0), "S", out=("E",))
        link = SimLink()
        link.send(host.load_frames(g))
        link.send(host.packet_frame((0, 0), "W", 1) + b"Q")
        link.wait_reply()
        link.send(b"R")
        link.wait_reply()
        link.send(b"Q")
        link.wait_reply()
        self.assertEqual(play(link), b"brq")

    def test_half_sent_command_is_dropped(self):
        link = SimLink()
        link.send(b"C\x00")           # abandoned
        link.lines.append("3 0")      # pause
        link.send(b"Q")
        link.wait_reply()
        self.assertEqual(play(link), b"q")


if __name__ == "__main__":
    unittest.main()
