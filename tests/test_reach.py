import unittest

from sim import Grid
from sim.jobs import JOIN, long_link, long_separate, run_order


def results(g):
    return run_order(g, "AB", at=JOIN), run_order(g, "BA", at=JOIN)


class ReachTests(unittest.TestCase):
    def test_keep_carries_history_through_relays(self):
        for relays in (0, 1, 2, 5, 20):
            self.assertEqual(results(long_link(relays)),
                             ([42, 52], [42, 62]), relays)

    def test_overwriting_loses_it_after_one_relay(self):
        for relays in (1, 2, 5):
            g = long_link(relays, mark="own")
            # The decider sees history W for both and treats them alike.
            ab, ba = results(g)
            self.assertEqual(ab, ba, relays)

    def test_separate_row_also_works(self):
        for relays in (0, 1, 5):
            self.assertEqual(results(long_separate(relays)),
                             ([42, 52], [42, 62]), relays)

    def test_only_one_join_can_be_remembered(self):
        """Two joins in a row: keeping the first hides the second, and back."""
        def history_at_end(mark, first, second):
            g = Grid()
            g.set_rule((0, 1), first, out=("E",))       # first join
            g.set_rule((1, 1), second, out=("E",), mark=mark)  # second join
            g.set_rule((1, 1), "W", out=("E",), mark=mark)
            g.set_rule((2, 1), "W")
            at, port = ((0, 1), first) if second == "W" else ((1, 1), second)
            g.inject(at, port, 1)
            g.run()
            return g.events[-1].history

        # keep: the end sees which way into the first join
        self.assertEqual(history_at_end("keep", "N", "W"), "N")
        self.assertEqual(history_at_end("keep", "W", "W"), "W")
        # own: the end sees only the way into the second join
        self.assertEqual(history_at_end("own", "N", "W"), "W")
        self.assertEqual(history_at_end("own", "W", "W"), "W")

    def test_bad_mark_rejected(self):
        with self.assertRaises(ValueError):
            Grid().set_rule((0, 0), "N", mark="both")


if __name__ == "__main__":
    unittest.main()
