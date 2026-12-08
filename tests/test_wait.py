import unittest

from sim import Grid
from vm.examples import EXAMPLES
from vm.session import Session


def join(op="add"):
    g = Grid(1, 1)
    for port in "NW":
        g.set_rule((0, 0), port, op=op, out=("E",), wait=True)
    return g


def feed(g, *arrivals):
    for port, value in arrivals:
        g.inject((0, 0), port, value)
        g.run()
    return [v for *_, v in g.outputs]


class WaitTests(unittest.TestCase):
    def test_either_order_gives_the_same_sum(self):
        self.assertEqual(feed(join(), ("N", 10), ("W", 5)), [15])
        self.assertEqual(feed(join(), ("W", 5), ("N", 10)), [15])

    def test_first_arrival_sends_nothing(self):
        g = join()
        self.assertEqual(feed(g, ("W", 5)), [])
        self.assertEqual((g.waiting[(0, 0)], g.held[(0, 0)]), ("W", 5))

    def test_values_go_in_arrival_order(self):
        self.assertEqual(feed(join("sub"), ("N", 10), ("W", 5)), [5])
        self.assertEqual(feed(join("sub"), ("W", 5), ("N", 10)), [251])  # -5

    def test_side_without_wait_acts_at_once(self):
        g = Grid(1, 1)
        g.set_rule((0, 0), "N", out=("E",), wait=True)
        g.set_rule((0, 0), "W", out=("E",))
        self.assertEqual(feed(g, ("N", 10), ("W", 5)), [5])
        self.assertEqual(g.waiting, {(0, 0): "N"})

    def test_same_side_twice_replaces(self):
        self.assertEqual(feed(join(), ("N", 1), ("N", 2), ("W", 5)), [7])

    def test_empty_again_after_firing(self):
        g = join()
        self.assertEqual(feed(g, ("N", 1), ("W", 2), ("W", 40), ("N", 2)), [3, 42])
        self.assertEqual(g.waiting, {})

    def test_a_zero_partner_still_counts(self):
        self.assertEqual(feed(join(), ("N", 0), ("W", 5)), [5])

    def test_next_cell_can_tell_who_came_first(self):
        for first, second, edge in (("N1", "W1", "E1"), ("W1", "N1", "N2")):
            s = Session()
            s.load(EXAMPLES["wait for both"])
            for name, value in ((first, 10), (second, 5)):
                s.queue(name, [value])
                s.run()
            self.assertEqual({k: [v for _, v in o] for k, o in s.outputs.items()},
                             {edge: [15]})

    def test_saved_files_and_board_check(self):
        s = Session()
        s.load(EXAMPLES["wait for both"])
        self.assertTrue(any("wait" in p for p in s.board_check()))
        t = Session()
        t.load(s.save())
        self.assertEqual(t.save(), s.save())
        old = s.save()
        for rule in old["rules"]:
            del rule["wait"]   # files saved before the setting existed
        t.load(old)
        self.assertFalse(any(r["wait"] for r in t.rule_list()))


if __name__ == "__main__":
    unittest.main()
