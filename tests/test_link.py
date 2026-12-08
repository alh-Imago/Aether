import json
import unittest

from sim import Grid
from vm.examples import EXAMPLES
from vm.session import Session


def cell(link=3, port="N", **kw):
    g = Grid(1, 1)
    g.set_rule((0, 0), port, out="opposite", link=link, **kw)
    return g


def feed(g, *values, side="N"):
    """Returns the exit side and score after each value."""
    seen = []
    for value in values:
        g.inject((0, 0), side, value & 0xFF)
        g.run()
        seen.append((g.events[-1].sent[0], g.events[-1].score[1]))
    return seen


class LinkTests(unittest.TestCase):
    def test_a_link_has_to_be_earned_and_can_be_lost(self):
        # plain exit is S, clockwise of S is W
        self.assertEqual(feed(cell(), 5, 9, 2, -1, -4),
                         [("S", 1), ("S", 2), ("W", 3), ("S", 2), ("S", 1)])

    def test_negative_turns_the_other_way(self):
        self.assertEqual(feed(cell(2), -1, -1), [("S", -1), ("E", -2)])

    def test_zero_leaves_the_score(self):
        self.assertEqual(feed(cell(1), 1, 0, 0), [("W", 1), ("W", 1), ("W", 1)])

    def test_score_stops_at_the_limits(self):
        g = cell()
        self.assertEqual(feed(g, *[1] * 20)[-1][1], 7)
        self.assertEqual(feed(g, *[-1] * 40)[-1][1], -8)

    def test_each_order_learns_on_its_own(self):
        g = Grid(1, 1)
        for pair in ("NW", "WN"):
            g.set_rule((0, 0), pair, op="add", out="opposite", link=2)
        for first, second in (("N", "W"), ("N", "W"), ("W", "N")):
            for side in (first, second):
                g.inject((0, 0), side, 1)
                g.run()
        self.assertEqual(g.scores, {((0, 0), ("NW", "*")): 2,
                                    ((0, 0), ("WN", "*")): 1})

    def test_reset_keeps_or_forgets(self):
        s = Session(1, 1)
        s.set_rule((0, 0), "cell", {"port": "N", "out": "opposite", "link": "2"})
        s.queue("N0", [1, 1])
        s.run()
        key = ((0, 0), ("N", "*"))
        s.reset()
        self.assertEqual(s.grid.scores[key], 2)
        s.resize(2, 2, "path")
        self.assertEqual(s.grid.scores[key], 2)
        s.forget()
        self.assertEqual(s.grid.scores, {})

    def test_changing_a_rule_starts_it_fresh(self):
        s = Session(1, 1)
        rule = {"port": "N", "out": "opposite", "link": 2}
        for change in (lambda: s.set_rule((0, 0), "cell", rule),
                       lambda: s.delete_rule((0, 0), "cell", "N", "*")):
            s.set_rule((0, 0), "cell", rule)
            s.queue("N0", [1])
            s.run()
            self.assertTrue(s.grid.scores)
            change()
            self.assertEqual(s.grid.scores, {})

    def test_what_was_learned_is_saved(self):
        s = Session()
        s.load(EXAMPLES["learning link"])
        s.queue("N1", [9, 9, 9, 9])
        s.queue("W1", [4, 4, 4, 4])
        s.run()
        self.assertEqual(sorted(s.outputs), ["E1", "S1", "W1"])
        self.assertEqual([v for _, v in s.outputs["W1"]], [5, 5])   # 3rd and 4th
        t = Session()
        t.load(json.loads(json.dumps(s.save())))
        self.assertEqual(t.save(), s.save())
        self.assertEqual(max(t.grid.scores.values()), 4)

    def test_bad_settings_refused(self):
        for kw in ({"link": 8}, {"link": -1}, {"link": 2, "turn": True}):
            with self.assertRaises(ValueError):
                Grid(1, 1).set_rule((0, 0), "N", **kw)

    def test_board_check_says_not_yet(self):
        s = Session()
        s.load(EXAMPLES["learning link"])
        self.assertTrue(any("weighted links" in p for p in s.board_check()))


if __name__ == "__main__":
    unittest.main()
