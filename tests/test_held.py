import unittest

from sim import Grid
from sim.jobs import shared_link, separate_links, run_order, cells_used


class HeldByteTests(unittest.TestCase):
    def one_cell(self, **rule):
        g = Grid()
        g.set_rule((0, 0), "W", out=("W",), **rule)
        return g

    def feed(self, g, *values):
        for v in values:
            g.inject((0, 0), "W", v)
            g.run()
        return [o[3] for o in g.outputs]

    def test_running_total(self):
        g = self.one_cell(op="add", k="held", store="out")
        self.assertEqual(self.feed(g, 5, 6, 7), [5, 11, 18])

    def test_previous_value(self):
        g = self.one_cell(op="add", k="held", store="in")
        self.assertEqual(self.feed(g, 5, 6, 7), [5, 11, 13])

    def test_reset_clears_held(self):
        g = self.one_cell(op="add", k="held", store="out")
        self.feed(g, 5)
        g.reset()
        self.assertEqual(self.feed(g, 5), [5])

    def test_blocked_value_does_not_overwrite_with_out(self):
        g = self.one_cell(op="ge", k=10, store="out")
        self.feed(g, 20, 3)
        self.assertEqual(g.held[(0, 0)], 20)

    def test_event_records_held(self):
        g = self.one_cell(store=9)
        self.feed(g, 1)
        self.assertEqual((g.events[0].held_before, g.events[0].held_after), (0, 9))


class OrderJobTests(unittest.TestCase):
    def test_shared_link_with_path_history(self):
        g = shared_link("path")
        self.assertEqual(run_order(g, "AB"), [42, 52])
        self.assertEqual(run_order(g, "BA"), [42, 62])

    def test_shared_link_without_path_history_cannot(self):
        for mode in ("none", "state"):
            g = shared_link(mode)
            self.assertEqual(run_order(g, "AB"), run_order(g, "BA"), mode)

    def test_without_history_separate_links_also_work(self):
        g = separate_links()
        self.assertEqual(run_order(g, "AB"), [42, 52])
        self.assertEqual(run_order(g, "BA"), [42, 62])
        self.assertEqual(cells_used(g) - cells_used(shared_link("path")), 2)


if __name__ == "__main__":
    unittest.main()
