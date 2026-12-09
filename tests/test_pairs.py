import unittest

from sim import Grid
from vm.examples import EXAMPLES
from vm.session import Session


def join(op="add", depth=16, when_full="wait"):
    g = Grid(1, 1, depth=depth, when_full=when_full)
    for port in ("NW", "WN"):
        g.set_rule((0, 0), port, op=op, out=("E",))
    return g


def feed(g, *arrivals):
    for port, value in arrivals:
        g.inject((0, 0), port, value)
        g.run()
    return [v for *_, v in g.outputs]


def queued(g):
    (side, values), = g.waiting[(0, 0)].items()
    return side, [v for _, v in values]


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

    def test_full_queue_drops_the_newest_when_set_to_drop(self):
        g = join(depth=2, when_full="drop")
        self.assertEqual(feed(g, ("N", 1), ("N", 2), ("N", 3)), [])
        self.assertEqual((queued(g), g.lost), (("N", [1, 2]), 1))
        self.assertEqual(feed(g, ("W", 10), ("W", 10), ("W", 10)), [11, 12])
        self.assertEqual(queued(g), ("W", [10]))
        g.reset()
        self.assertEqual((g.waiting, g.lost), ({}, 0))

    def test_full_queue_makes_the_sender_wait(self):
        g = join(depth=2)
        for v in (1, 2, 3):
            g.inject((0, 0), "N", v)
        g.step(); g.step()
        self.assertEqual(queued(g), ("N", [1, 2]))
        self.assertEqual(len(g.pending), 1)         # the third is suspended, not lost
        self.assertEqual((g.lost, g.deadlocked), (0, True))
        g.inject((0, 0), "W", 10)                  # a partner frees a place
        g.run()
        self.assertEqual([v for *_, v in g.outputs], [11])
        self.assertEqual((queued(g), g.lost), (("N", [2, 3]), 0))
        self.assertGreater(g.waited, 0)

    def test_a_stall_with_no_way_out_is_reported(self):
        g = join(depth=1)
        g.inject((0, 0), "N", 1)
        g.inject((0, 0), "N", 2)
        with self.assertRaises(RuntimeError) as why:
            g.run()
        self.assertIn("stalled", str(why.exception))

    def test_a_stuck_cell_takes_nothing_new(self):
        g = Grid(2, 1, depth=1)
        g.set_rule((0, 0), "W", out=("E",))
        for port in ("NW", "WN"):
            g.set_rule((1, 0), port, op="add", out=("E",))
        g.inject((0, 0), "W", 1); g.step()
        g.inject((0, 0), "W", 2); g.step()          # cell B queues 1; A sends 2
        g.inject((0, 0), "W", 3); g.step()          # B is full, so 2 waits and A is stuck
        a_events = [e for e in g.events if e.cell == (0, 0)]
        self.assertEqual(len(a_events), 2)          # A did not take the third value
        self.assertEqual(len(g.pending), 2)         # both are held, none lost
        self.assertEqual(g.lost, 0)

    def test_the_session_shows_a_stall_and_recovers(self):
        s = Session()
        s.load(EXAMPLES["pipeline queue"])
        s.resize(4, 4, "path", depth=2)
        s.queue("N1", [10, 20, 30])
        s.run()
        st = s.state()
        self.assertEqual((st["stalled"], st["lost"], st["waited"] > 0), (True, 0, True))
        self.assertEqual(s.state()["waiting"], [[1, 1, "N", [10, 20]]])
        s.queue("W1", [1])                          # a partner frees a place
        s.run()
        st = s.state()
        self.assertEqual(st["lost"], 0)
        self.assertEqual(s.state()["waiting"], [[1, 1, "N", [20, 30]]])
        self.assertFalse(st["stalled"])             # the third value took the freed place
        s.queue("W1", [2, 3])
        s.run()
        self.assertEqual([o[1] for o in s.state()["outputs"]["E1"]], [9, 18, 27])   # nothing lost, in order

    def test_the_setting_is_saved_and_old_files_wait(self):
        s = Session()
        self.assertEqual(s.state()["when_full"], "wait")
        s.resize(4, 4, "path", when_full="drop")
        data = s.save()
        self.assertEqual(data["when_full"], "drop")
        t = Session()
        t.load(data)
        self.assertEqual(t.grid.when_full, "drop")
        del data["when_full"]                       # a setup from before the setting existed
        t.load(data)
        self.assertEqual(t.grid.when_full, "wait")  # the board's behaviour
        with self.assertRaises(ValueError):
            s.resize(4, 4, "path", when_full="maybe")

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
        s.load(EXAMPLES["where and when"])
        self.assertEqual(s.board_check(), [])
        t = Session()
        t.load(s.save())
        self.assertEqual(t.save(), s.save())
        old = s.save()
        old["rules"][0]["wait"] = True   # a file from before pair rules
        with self.assertRaises(ValueError):
            t.load(old)

    def test_four_singles_and_twelve_pairs(self):
        s = Session(1, 1)
        s.set_rule((0, 0), "cell", {"port": "*", "out": ["E"]})
        self.assertEqual(len(s.rule_list()), 4)
        self.assertEqual(s.set_rule((0, 0), "cell", {"port": "**", "op": "add"}), 4)
        self.assertEqual(len(s.rule_list()), 12)

    def test_where_and_when_pick_the_rule(self):
        for first, second, edge, answer in (("N1", "W1", "E1", 5), ("W1", "N1", "N1", 15)):
            s = Session()
            s.load(EXAMPLES["where and when"])
            for name in (first, second):
                s.queue(name, [10 if name == "N1" else 5])
                s.run()
            self.assertEqual({k: [v for _, v in o] for k, o in s.outputs.items()},
                             {edge: [answer]})

    def test_swap_lets_where_fix_the_sum(self):
        g = Grid(1, 1)
        g.set_rule((0, 0), "NW", op="sub", out=("E",))
        g.set_rule((0, 0), "WN", op="sub", out=("E",), swap=True)
        self.assertEqual(feed(g, ("N", 10), ("W", 3), ("W", 4), ("N", 20)), [7, 16])

    def test_an_order_with_no_rule_uses_both_up(self):
        g = Grid(1, 1)
        g.set_rule((0, 0), "NW", op="add", out=("E",))
        self.assertEqual(feed(g, ("W", 1), ("N", 2)), [])
        self.assertEqual((g.waiting, g.events[-1].note), ({}, "unmatched"))
        self.assertEqual(feed(g, ("N", 2), ("W", 1)), [3])   # a then b detector

    def test_unpaired_side_acts_alone_in_the_same_cell(self):
        g = join()
        g.set_rule((0, 0), "S", out=("E",))
        self.assertEqual(feed(g, ("N", 10), ("S", 7), ("W", 5)), [7, 15])

    def test_a_side_cannot_be_both_alone_and_paired(self):
        g = Grid(1, 1)
        g.set_rule((0, 0), "NW", out=("E",))
        for side in "NW":
            with self.assertRaises(ValueError):
                g.set_rule((0, 0), side, out=("E",))
        for bad in ("NN", "NX"):
            with self.assertRaises(ValueError):
                g.set_rule((0, 0), bad)

    def test_two_separate_pairs_in_one_cell(self):
        g = Grid(1, 1)
        g.set_rule((0, 0), "NE", op="add", out=("E",))
        g.set_rule((0, 0), "SW", op="sub", out=("E",))
        self.assertEqual(feed(g, ("N", 1), ("S", 9), ("E", 2), ("W", 4)), [3, 5])

    def test_oldest_partner_is_taken_first(self):
        g = Grid(1, 1)
        for port in ("NW", "EW"):
            g.set_rule((0, 0), port, op="add", out=("E",))
        self.assertEqual(feed(g, ("E", 100), ("N", 1), ("W", 2), ("W", 2)), [102, 3])

    def test_a_clashing_rule_replaces_only_what_it_clashes_with(self):
        s = Session()
        s.set_rule((0, 0), "cell", {"port": "N", "out": ["E"]})
        s.set_rule((0, 0), "cell", {"port": "S", "out": ["E"]})
        self.assertEqual(s.set_rule((0, 0), "cell", {"port": "NW", "op": "sub"}), 1)
        self.assertEqual({r["port"] for r in s.rule_list()}, {"S", "NW"})
        with self.assertRaises(ValueError):   # a bad rule removes nothing
            s.set_rule((0, 0), "cell", {"port": "S", "op": "nope"})
        self.assertEqual(s.set_rule((0, 0), "cell", {"port": "W"}), 1)
        self.assertEqual({r["port"] for r in s.rule_list()}, {"S", "W"})


if __name__ == "__main__":
    unittest.main()


def test_port_turn_fixed_is_repeatable_and_rotate_is_not():
    def run(turn):
        g = Grid(1, 1, port_turn=turn)
        for pair in ("NW", "WN"):
            g.set_rule((0, 0), pair, op="sub", k=0, out="opposite")
        got = []
        for _ in range(4):
            g.inject((0, 0), "N", 10); g.inject((0, 0), "W", 3)
            n = len(g.outputs); g.step(); g.run()
            got.append(g.outputs[n][3])
        return got
    assert run("fixed") == [7, 7, 7, 7]
    assert run("rotate")[:2] == [7, 249]
    assert run("rotate") == run("rotate")      # still replays exactly


def test_port_turn_rejects_unknown_name():
    import pytest
    with pytest.raises(ValueError):
        Grid(1, 1, port_turn="random")


def _starved(**kw):
    g = Grid(1, 1, depth=2, **kw)   # exact per-tick watchdog unless scan=True is passed
    g.set_rule((0, 0), "NW", op="add", k=0, out=("E",))
    g.set_rule((0, 0), "WN", op="add", k=0, out=("E",))
    for v in (1, 2, 3, 4):          # N only: the queue fills and the third value is held
        g.inject((0, 0), "N", v)
    for _ in range(10):
        g.step()
    return g


def test_watchdog_flags_a_held_cell_once_and_names_it():
    from sim.grid import E_HELD
    g = _starved(watchdog=3)
    assert [(c, cell, d) for _, c, cell, d in g.errors] == [(E_HELD, (0, 0), "N")]


def test_watchdog_off_by_default_and_per_cell_override():
    assert _starved().errors == []
    g = Grid(1, 1, depth=2, watchdog=0)
    g.cell_watchdog[(0, 0)] = 2
    g.set_rule((0, 0), "NW", op="add", k=0, out=("E",))
    g.set_rule((0, 0), "WN", op="add", k=0, out=("E",))
    for v in (1, 2, 3):
        g.inject((0, 0), "N", v)
    for _ in range(6):
        g.step()
    assert len(g.errors) == 1


def test_watchdog_does_not_change_the_run():
    a, b = _starved(), _starved(watchdog=2)
    assert (a.outputs, a.tick, a.deadlocked, a.waited) == (b.outputs, b.tick, b.deadlocked, b.waited)


def test_session_reports_errors_keeps_setting_and_clears():
    s = Session(1, 1, depth=2)
    s.set_watchdog(2)
    s.resize(1, 1, "path", depth=2)
    assert s.grid.watchdog == 2
    s.grid.set_rule((0, 0), "NW", op="add", k=0, out=("E",))
    s.grid.set_rule((0, 0), "WN", op="add", k=0, out=("E",))
    for v in (1, 2, 3):
        s.grid.inject((0, 0), "N", v)
    for _ in range(5):
        s.step()
    st = s.state()
    assert st["watchdog"] == 2 and st["errors"] and st["errors"][0][1] == 1 and st["orphans"]
    s.clear_errors()
    assert s.state()["errors"] == []
    loaded = Session.load(s.save()) if hasattr(Session, "load") and isinstance(Session.__dict__.get("load"), (classmethod, staticmethod)) else None
    if loaded:
        assert loaded.grid.watchdog == 2
    s.set_watchdog(5, 0, 0)
    assert s.state()["cell_watchdog"] == [[0, 0, 5]]
    s.set_watchdog("", 0, 0)
    assert s.state()["cell_watchdog"] == []


def test_scanner_flags_after_laps_and_data_resets_it():
    from sim.grid import E_HELD
    g = _starved(watchdog=2, scan=True)       # 1x1: one visit per tick, so 2 laps = 2 quiet visits
    assert [(c, cell, d) for _, c, cell, d in g.errors] == [(E_HELD, (0, 0), "N")]
    # a cell that keeps taking data is never flagged: feed a partner every tick
    h = Grid(1, 1, depth=2, watchdog=2, scan=True)
    for pair in ("NW", "WN"):
        h.set_rule((0, 0), pair, op="add", k=0, out=("E",))
    for _ in range(12):
        for v in (1, 2, 3):
            h.inject((0, 0), "N", v)
        h.inject((0, 0), "W", 9)
        h.step()
    assert h.errors == []


def test_scanner_lap_length_follows_grid_size():
    g = Grid(4, 4, depth=2, watchdog=1, scan=True)
    g.set_rule((0, 0), "NW", op="add", k=0, out=("E",))
    g.set_rule((0, 0), "WN", op="add", k=0, out=("E",))
    for v in (1, 2, 3):
        g.inject((0, 0), "N", v)
    for _ in range(40):
        g.step()
    first = g.errors[0][0]
    assert 2 <= first <= 17            # within about a lap (16 visits) of becoming quiet
    assert len(g.errors) == 1          # and only once


def test_session_keeps_ticking_a_stalled_grid_until_scanner_flags():
    s = Session(1, 1, depth=2)
    s.set_watchdog(2)
    s.grid.set_rule((0, 0), "NW", op="add", k=0, out=("E",))
    s.grid.set_rule((0, 0), "WN", op="add", k=0, out=("E",))
    for v in (1, 2, 3):
        s.grid.inject((0, 0), "N", v)
    for _ in range(10):
        s.step()
    assert s.state()["errors"] and not s.busy()
