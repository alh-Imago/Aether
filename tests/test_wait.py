import unittest

from sim import Grid
from vm.examples import EXAMPLES
from vm.session import Session


def join(op="add", depth=16):
    g = Grid(1, 1, depth=depth)
    for port in "NW":
        g.set_rule((0, 0), port, op=op, out=("E",), wait=True)
    return g


def feed(g, *arrivals):
    for port, value in arrivals:
        g.inject((0, 0), port, value)
        g.run()
    return [v for *_, v in g.outputs]


def queued(g):
    side, values = g.waiting[(0, 0)]
    return side, list(values)


class WaitTests(unittest.TestCase):
    def test_either_order_gives_the_same_sum(self):
        self.assertEqual(feed(join(), ("N", 10), ("W", 5)), [15])
        self.assertEqual(feed(join(), ("W", 5), ("N", 10)), [15])

    def test_first_arrival_sends_nothing(self):
        g = join()
        self.assertEqual(feed(g, ("W", 5)), [])
        self.assertEqual(queued(g), ("W", [5]))
        self.assertEqual(g.held, {})   # the queue is not the held byte

    def test_values_go_in_arrival_order(self):
        self.assertEqual(feed(join("sub"), ("N", 10), ("W", 5)), [5])
        self.assertEqual(feed(join("sub"), ("W", 5), ("N", 10)), [251])  # -5

    def test_queue_pairs_oldest_first(self):
        g = join("sub")
        out = feed(g, ("N", 10), ("N", 20), ("N", 30), ("W", 1), ("W", 2), ("W", 3))
        self.assertEqual(out, [9, 18, 27])
        self.assertEqual(g.waiting, {})

    def test_queue_changes_side_once_drained(self):
        g = join("sub")
        self.assertEqual(feed(g, ("N", 10), ("W", 1), ("W", 2), ("N", 9)), [9, 249])

    def test_full_queue_drops_the_newest(self):
        g = join(depth=2)
        self.assertEqual(feed(g, ("N", 1), ("N", 2), ("N", 3)), [])
        self.assertEqual((queued(g), g.lost), (("N", [1, 2]), 1))
        self.assertEqual(feed(g, ("W", 10), ("W", 10), ("W", 10)), [11, 12])
        self.assertEqual(queued(g), ("W", [10]))
        g.reset()
        self.assertEqual((g.waiting, g.lost), ({}, 0))

    def test_pipeline_example_and_depth_is_saved(self):
        s = Session()
        s.load(EXAMPLES["pipeline queue"])
        s.queue("N1", [10, 20, 30])
        s.run()
        self.assertEqual(s.state()["waiting"], [[1, 1, "N", [10, 20, 30]]])
        s.queue("W1", [1, 2, 3])
        s.run()
        self.assertEqual([v for _, v in s.outputs["E1"]], [9, 18, 27])
        s.resize(4, 4, "path", 4)
        t = Session()
        t.load(s.save())
        self.assertEqual(t.grid.depth, 4)
        t.resize(3, 3, "path")
        self.assertEqual(t.grid.depth, 4)
        for bad in (0, 65):
            with self.assertRaises(ValueError):
                t.resize(3, 3, "path", bad)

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

    def test_a_cell_cannot_be_half_two_input(self):
        g = Grid(1, 1)
        g.set_rule((0, 0), "N", out=("E",), wait=True)
        with self.assertRaises(ValueError):
            g.set_rule((0, 0), "W", out=("E",))

    def test_any_side_makes_the_whole_cell_wait(self):
        for first, second in (("N", "S"), ("E", "W"), ("S", "E")):
            s = Session(1, 1)
            s.set_rule((0, 0), "cell", {"port": "*", "op": "add", "wait": True,
                                        "out": ["E"]})
            s.queue(f"{first}0", [10])
            s.run()
            self.assertEqual(s.outputs, {})   # never runs against 0
            s.queue(f"{second}0", [5])
            s.run()
            self.assertEqual([v for _, v in s.outputs["E0"]], [15])

    def test_changing_kind_replaces_the_other_rules(self):
        s = Session()
        plain = {"port": "N", "out": ["E"]}
        both = {"port": "*", "op": "sub", "wait": True, "out": ["E"]}
        s.set_rule((0, 0), "cell", plain)
        self.assertEqual(s.set_rule((0, 0), "cell", both), 1)
        self.assertEqual(len(s.rule_list()), 4)
        with self.assertRaises(ValueError):   # a bad rule removes nothing
            s.set_rule((0, 0), "cell", dict(plain, op="nope"))
        self.assertEqual(len(s.rule_list()), 4)
        self.assertEqual(s.set_rule((0, 0), "cell", plain), 4)
        self.assertEqual(len(s.rule_list()), 1)


if __name__ == "__main__":
    unittest.main()
