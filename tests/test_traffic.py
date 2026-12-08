"""The traffic test, run on the board design in simulation (needs iverilog)."""
import contextlib
import io
import shutil
import unittest

from host import traffic
from host.aether_host import load_frames
from tests.test_board import SimLink, Replay, play

COUNT = 100
PERIODS = (16, 4, 2)


@unittest.skipUnless(shutil.which("iverilog"), "iverilog not installed")
class TrafficTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        link = SimLink()
        for _, build in traffic.LAYOUTS:
            grid, sources = build()
            link.send(load_frames(grid))
            for period in PERIODS:
                link.send(b"R")
                link.wait_reply()
                for ch, source in enumerate(sources):
                    link.send(traffic.source_frame(ch, source, period, COUNT))
                link.send(b"TQ")
                link.wait_reply()
                link.send(b"S")
                link.lines.append("3 0")
                link.lines.append("3 0")
        replay = Replay(play(link))
        with contextlib.redirect_stdout(io.StringIO()):
            cls.results, cls.bad = traffic.run_all(replay, COUNT, PERIODS)
        cls.left = replay.data

    def get(self, shared, period):
        return self.results[traffic.LAYOUTS[0 if shared else 1][0], period]

    def test_nothing_lost_or_misrouted(self):
        self.assertEqual((self.bad, self.left), (0, b""))

    def test_light_traffic_costs_the_same(self):
        for period in (16, 4):
            gap = self.get(True, period)["clocks"] - self.get(False, period)["clocks"]
            self.assertLess(abs(gap), 10, period)

    def test_flat_out_shared_road_takes_twice_as_long(self):
        ratio = self.get(True, 2)["clocks"] / self.get(False, 2)["clocks"]
        self.assertAlmostEqual(ratio, 2.0, delta=0.15)

    def test_fixed_priority_starves_b(self):
        a, b = self.get(True, 2)["done"]
        self.assertLess(a, 0.6 * b)

    def test_layouts_agree_with_python_simulator(self):
        for _, build in traffic.LAYOUTS:
            grid, sources = build()
            for cell, port, value, exit_edge in sources:
                grid.reset()
                grid.inject(cell, port, value)
                (_, out_cell, out_port, out_value), = grid.run()
                self.assertEqual(
                    (traffic.edge(out_cell, out_port), out_value),
                    (exit_edge, value))


if __name__ == "__main__":
    unittest.main()
