"""The pair board, driven through its UART pins in simulation (needs iverilog)."""
import contextlib
import io
import shutil
import unittest

from host import pairs
from host.aether_host import (JOBS, FROM, load_frames, packet_frame,
                              pair_config)
from host.traffic import source_frame
from tests.test_board import SimLink, Replay, play
from vm.examples import EXAMPLES

COUNT = 100
PERIODS = (16, 2)


@unittest.skipUnless(shutil.which("iverilog"), "iverilog not installed")
class PairBoardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        link = SimLink()
        link.send(b"I")
        link.wait_identify()
        for _, example, text in pairs.JOBS:
            session = pairs.board_session(EXAMPLES[example])
            link.send(load_frames(session.grid, pair_config) + b"R")
            link.wait_reply()
            for name, value in pairs.parse_sends(text):
                cell, side = session.edge_cell(name)
                link.send(packet_frame(cell, side, value) + b"Q")
                link.wait_reply()
            for cell, address, _ in pairs.linked_entries(session):
                link.send(bytes([ord("L"), cell, address]))
                link.wait_reply()
        # the first board's order jobs, loaded into pair cells
        link.send(b"I")
        for _, grid, at in JOBS:
            link.send(load_frames(grid, pair_config))
            for order in ("AB", "BA"):
                link.send(b"R")
                link.wait_reply()
                for source in order:
                    link.send(packet_frame(at, FROM[source], 42) + b"Q")
                    link.wait_reply()
        grid, sources = pairs.speed_layout()
        link.send(load_frames(grid, pair_config))
        for period in PERIODS:
            link.send(b"R")
            link.wait_reply()
            for channel, source in enumerate(sources):
                link.send(source_frame(channel, source, period, COUNT))
            link.send(b"TQ")
            link.wait_reply()
            link.send(b"S")
            link.lines.append("3 0")
            link.lines.append("3 0")
        replay = Replay(play(link, pair=1))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            pairs.identify(replay)
            cls.pair_failures = pairs.run_pair_jobs(replay)
            cls.order_failures = pairs.run_jobs(replay, config=pair_config, kind=b"L")
            cls.results, cls.bad = pairs.run_speed(replay, COUNT, PERIODS)
        cls.text, cls.left = out.getvalue(), replay.data

    def test_where_and_when_jobs(self):
        self.assertEqual(self.pair_failures, 0, self.text)

    def test_order_jobs_still_work(self):
        self.assertEqual(self.order_failures, 0, self.text)

    def test_nothing_lost_at_full_speed(self):
        self.assertEqual((self.bad, self.left), (0, b""), self.text)
        # one clock to queue the first value, two to join and send
        self.assertAlmostEqual(self.results[2]["clocks"] / COUNT, 3.0, delta=0.5)


if __name__ == "__main__":
    unittest.main()
