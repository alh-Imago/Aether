import unittest

from sim import Grid, ANY


def two_routes(mode):
    """Two routes that join and reach cell C from the same side.

    B (1,1) is entered from the north or the west and sends east to C (2,1).
    In path mode C adds 1 or 100 depending on how the value reached B.
    """
    g = Grid(mode=mode)
    g.set_rule((1, 1), "N", out=("E",))
    g.set_rule((1, 1), "W", out=("E",))
    if mode == "path":
        g.set_rule((2, 1), "W", "N", op="add", k=1, out=("E",))
        g.set_rule((2, 1), "W", "W", op="add", k=100, out=("E",))
    else:
        g.set_rule((2, 1), "W", ANY, op="add", k=1, out=("E",))
    g.set_rule((3, 1), "W", out=("E",))  # carry the result off the grid
    return g


def send(g, port, value):
    """Inject at B, run, and return the value that arrived out of the grid."""
    g.inject((1, 1), port, value)
    before = len(g.outputs)
    g.run()
    return [o[3] for o in g.outputs[before:]]


class RouteTests(unittest.TestCase):
    def test_path_mode_tells_routes_apart(self):
        g = two_routes("path")
        self.assertEqual(send(g, "N", 42), [43])
        g.reset()
        self.assertEqual(send(g, "W", 42), [142])

    def test_other_modes_see_no_difference_at_c(self):
        for mode in ("none", "state"):
            g = two_routes(mode)
            first = send(g, "N", 42)
            g.reset()
            self.assertEqual(first, send(g, "W", 42), mode)


class OrderTests(unittest.TestCase):
    """A then B against B then A, as two separate packets."""

    def test_path_history_alone_does_not_see_order(self):
        g = two_routes("path")
        ab = send(g, "N", 42) + send(g, "W", 42)
        g.reset()
        ba = send(g, "W", 42) + send(g, "N", 42)
        self.assertEqual(sorted(ab), sorted(ba))  # each packet unaffected

    def test_cell_state_does_see_order(self):
        def run(first, second):
            g = Grid(mode="state")
            for port in ("N", "W"):
                g.set_rule((1, 1), port, ANY, out=("E",))
            g.set_rule((1, 1), "W", "N", op="add", k=1, out=("E",))
            for x in (2, 3):
                g.set_rule((x, 1), "W", out=("E",))
            send(g, first, 42)
            return send(g, second, 42)

        self.assertEqual(run("N", "W"), [43])  # W after N
        self.assertEqual(run("W", "N"), [42])  # N after W


class BehaviourTests(unittest.TestCase):
    def test_same_tick_order_is_fixed(self):
        def run(order):
            g = Grid(mode="state")
            g.set_rule((0, 0), "N")
            g.set_rule((0, 0), "W")
            for port in order:
                g.inject((0, 0), port, 1)
            g.run()
            return [(e.port, e.history) for e in g.events]

        self.assertEqual(run("NW"), [("N", "-"), ("W", "N")])
        self.assertEqual(run("WN"), run("NW"))

    def test_replay_is_identical(self):
        g = two_routes("path")
        send(g, "N", 7)
        first = list(g.events)
        g.reset()
        send(g, "N", 7)
        self.assertEqual(first, g.events)

    def test_no_rule_drops_and_is_logged(self):
        g = Grid()
        g.inject((0, 0), "N", 5)
        self.assertEqual(g.run(), [])
        self.assertIsNone(g.events[0].rule)

    def test_values_are_8_bit(self):
        g = Grid()
        g.set_rule((0, 0), "W", op="add", k=10, out=("W",))
        g.inject((0, 0), "W", 250)
        self.assertEqual(g.run()[0][3], 4)

    def test_loop_is_reported(self):
        g = Grid()
        g.set_rule((0, 0), "W", out=("E",))
        g.set_rule((1, 0), "W", out=("W",))
        g.set_rule((0, 0), "E", out=("E",))
        g.inject((0, 0), "W", 1)
        with self.assertRaises(RuntimeError):
            g.run(max_ticks=20)

    def test_history_rule_rejected_in_none_mode(self):
        with self.assertRaises(ValueError):
            Grid(mode="none").set_rule((0, 0), "N", "W")


if __name__ == "__main__":
    unittest.main()
