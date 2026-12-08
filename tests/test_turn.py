import unittest

from host.aether_host import cell_config
from sim import Grid
from vm.examples import EXAMPLES
from vm.session import Session


def one_cell(port, **rule):
    g = Grid(1, 1)
    g.set_rule((0, 0), port, out="opposite", **rule)
    return g


def exits(g, *arrivals):
    for side, value in arrivals:
        g.inject((0, 0), side, value)
        g.run()
    return {edge: v for _, _, edge, v in g.outputs}


class TurnTests(unittest.TestCase):
    def test_single_goes_to_its_opposite(self):
        for side, other in zip("NESW", "SWNE"):
            self.assertEqual(exits(one_cell(side), (side, 9)), {other: 9})

    def test_pair_goes_to_both_opposites(self):
        g = one_cell("NW", op="add")
        self.assertEqual(exits(g, ("N", 1), ("W", 2)), {"S": 3, "E": 3})

    def test_single_turns_by_sign(self):
        # arrives N, so the plain exit is S
        for value, edge in ((5, "W"), (127, "W"), (0, "S"), (128, "E"), (255, "E")):
            g = one_cell("N", turn=True)
            self.assertEqual(exits(g, ("N", value)), {edge: value}, value)

    def test_pair_turns_by_sign_of_the_result(self):
        for a, b, edges in ((9, 4, "WS"), (4, 4, "SE"), (4, 9, "EN")):
            g = one_cell("NW", op="sub", turn=True)
            result = (a - b) & 0xFF
            self.assertEqual(exits(g, ("N", a), ("W", b)),
                             {edge: result for edge in edges})

    def test_chosen_outputs_turn_too(self):
        g = Grid(1, 1)
        g.set_rule((0, 0), "N", out=("W",), turn=True)
        self.assertEqual(exits(g, ("N", 1)), {"N": 1})   # W clockwise is N

    def test_example_steers_to_the_edges_either_order(self):
        for n, w, edges in ((9, 4, ("S1", "W1")), (4, 4, ("E1", "S1")),
                            (4, 9, ("E1", "N1"))):
            for order in (("N1", "W1"), ("W1", "N1")):
                s = Session()
                s.load(EXAMPLES["turn by sign"])
                for name in order:
                    s.queue(name, [n if name == "N1" else w])
                    s.run()
                self.assertEqual(sorted(s.outputs), sorted(edges), (n, w, order))

    def test_negative_input_and_save(self):
        s = Session(1, 1)
        s.set_rule((0, 0), "cell", {"port": "*", "out": "opposite", "turn": True})
        s.queue("N0", ["-3"])
        s.run()
        self.assertEqual([v for _, v in s.outputs["E0"]], [253])
        t = Session()
        t.load(s.save())
        self.assertEqual(t.save(), s.save())
        for bad in (-129, 256):
            with self.assertRaises(ValueError):
                s.queue("N0", [bad])

    def test_board_takes_opposite_but_not_turn(self):
        plain = one_cell("N").rules[(0, 0)]
        chosen = Grid(1, 1)
        chosen.set_rule((0, 0), "N", out=("S",))
        self.assertEqual(cell_config(plain), cell_config(chosen.rules[(0, 0)]))
        with self.assertRaises(ValueError):
            cell_config(one_cell("N", turn=True).rules[(0, 0)])


if __name__ == "__main__":
    unittest.main()
