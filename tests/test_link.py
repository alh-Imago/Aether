import json
import unittest

from sim import Grid
from sim.grid import turning
from vm.examples import EXAMPLES
from vm.session import Session


def cell(link=3, port="N", **kw):
    g = Grid(1, 1)
    g.set_rule((0, 0), port, out="opposite", link=link, **kw)
    return g


def feed(g, *values, side="N"):
    """Returns the exit side, strength and lean after each value."""
    seen = []
    for value in values:
        g.inject((0, 0), side, value & 0xFF)
        g.run()
        seen.append((g.events[-1].sent[0],) + g.events[-1].link[1])
    return seen


def two_subjects(fade):
    """One cell, linked N and E sides: N is the link watched, E is other work."""
    g = cell(2, "N", fade=fade)
    g.set_rule((0, 0), "E", out="opposite")
    return g


KEY = ((0, 0), ("N", "*"))


def other(g, times):
    for _ in range(times):
        g.inject((0, 0), "E", 1)
        g.run()


class LinkTests(unittest.TestCase):
    def test_a_link_has_to_be_earned(self):
        # plain exit is S, clockwise of S is W
        self.assertEqual(feed(cell(), 5, 9, 2), [("S", 1, 1), ("S", 2, 2), ("W", 3, 3)])

    def test_the_lean_picks_the_way(self):
        self.assertEqual(feed(cell(2), -1, -1), [("S", 1, -1), ("E", 2, -2)])
        # strong, but the results cancel: related, with no direction
        self.assertEqual(feed(cell(2), 1, -1), [("S", 1, 1), ("S", 2, 0)])

    def test_meeting_counts_whatever_the_result(self):
        self.assertEqual(feed(cell(3), 0, 0, 0)[-1], ("S", 3, 0))
        g = cell(3, op="ge", k=10)   # every value blocked
        for _ in range(3):
            g.inject((0, 0), "N", 1)
            g.run()
        self.assertEqual(g.links[KEY], (3, 0, 0))

    def test_numbers_stop_at_the_limits(self):
        g = cell()
        self.assertEqual(feed(g, *[1] * 20)[-1][1:], (7, 7))
        self.assertEqual(feed(g, *[-1] * 40)[-1][1:], (7, -8))

    def test_other_work_fades_a_link_until_it_is_forgotten(self):
        g = two_subjects(fade=2)
        feed(g, 1, 1, 1)
        other(g, 1)
        self.assertEqual(g.links[KEY], (3, 3, 1))
        other(g, 1)
        self.assertEqual(g.links[KEY], (2, 3, 0))
        self.assertEqual(g.events[-1].faded, ((("N", "*"), 2),))
        other(g, 4)
        self.assertNotIn(KEY, g.links)
        self.assertEqual(feed(g, 1), [("S", 1, 1)])   # lean went too

    def test_one_meeting_restores_a_little_faded_link(self):
        g = two_subjects(fade=1)
        feed(g, 1, 1)
        other(g, 1)                 # strength 1, under the 2 needed
        self.assertEqual(feed(g, 0), [("W", 2, 2)])
        other(g, 2)
        self.assertNotIn(KEY, g.links)

    def test_use_restarts_the_fade_count(self):
        g = two_subjects(fade=3)
        feed(g, 1)
        for _ in range(5):
            other(g, 2)
            feed(g, 1)
        self.assertEqual(g.links[KEY][0], 6)

    def test_quiet_and_no_fade_keep_a_link(self):
        g = two_subjects(fade=1)
        feed(g, 1, 1)
        for _ in range(50):
            g.step()                # time alone does nothing
        self.assertEqual(g.links[KEY], (2, 2, 0))
        g = two_subjects(fade=0)
        feed(g, 1, 1)
        other(g, 50)
        self.assertEqual(g.links[KEY], (2, 2, 0))

    def test_each_order_learns_on_its_own(self):
        g = Grid(1, 1)
        for pair in ("NW", "WN"):
            g.set_rule((0, 0), pair, op="add", out="opposite", link=2)
        for first, second in (("N", "W"), ("N", "W"), ("W", "N")):
            for side in (first, second):
                g.inject((0, 0), side, 1)
                g.run()
        self.assertEqual(g.links, {((0, 0), ("NW", "*")): (2, 2, 0),
                                   ((0, 0), ("WN", "*")): (1, 1, 0)})

    def test_reset_keeps_or_forgets(self):
        s = Session(1, 1)
        s.set_rule((0, 0), "cell", {"port": "N", "out": "opposite", "link": "2",
                                    "fade": "4"})
        s.queue("N0", [1, 1])
        s.run()
        s.reset()
        self.assertEqual(s.grid.links[KEY], (2, 2, 0))
        s.resize(2, 2, "path")
        self.assertEqual(s.grid.links[KEY], (2, 2, 0))
        self.assertEqual(s.grid.rules[(0, 0)][("N", "*")].fade, 4)
        s.forget()
        self.assertEqual(s.grid.links, {})

    def test_changing_a_rule_starts_it_fresh(self):
        s = Session(1, 1)
        rule = {"port": "N", "out": "opposite", "link": 2}
        for change in (lambda: s.set_rule((0, 0), "cell", rule),
                       lambda: s.delete_rule((0, 0), "cell", "N", "*")):
            s.set_rule((0, 0), "cell", rule)
            s.queue("N0", [1])
            s.run()
            self.assertTrue(s.grid.links)
            change()
            self.assertEqual(s.grid.links, {})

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
        self.assertEqual(max(t.grid.links.values()), (4, 4, 0))

    def test_the_example_has_two_subjects_that_fade_each_other(self):
        s = Session()
        s.load(EXAMPLES["learning link"])
        key = ((1, 1), ("NW", "*"))
        s.queue("N1", [9] * 3)
        s.queue("W1", [4] * 3)
        s.run()
        self.assertEqual(s.grid.links[key], (3, 3, 0))
        s.queue("S1", [2] * 6)
        s.queue("E1", [7] * 6)
        s.run()
        self.assertEqual(s.grid.links[key][:2], (1, 3))
        self.assertTrue(any("link fades to 2" in line for line in s.state()["log"]))

    def test_history_says_what_each_link_did_and_survives_reset(self):
        s = Session()
        s.load(EXAMPLES["learning link"])
        s.queue("N1", [9])
        s.queue("W1", [4])
        s.run()
        s.reset()
        self.assertEqual(s.state()["history"], [
            {"x": 1, "y": 1, "entry": "NW", "values": [9, 4], "answer": 5,
             "sent": ["S", "E"], "way": 0, "strength": 1, "lean": 1}])
        s.queue("E1", [8] * 3)
        s.queue("S1", [1] * 3)
        s.run()
        self.assertIn({"x": 1, "y": 1, "entry": "NW", "faded": 0},
                      s.state()["history"])
        s.forget()
        self.assertEqual(s.state()["history"], [])

    def test_two_levels(self):
        s = Session()
        s.load(EXAMPLES["two levels"])

        def send(**values):
            s.outputs = {}   # not reset(): that would empty the waiting queues
            for name, got in values.items():
                s.queue(name, got)
            s.run()
            return {k: [v for _, v in got] for k, got in s.outputs.items()}

        def waiting():
            return [(row[:3], row[3]) for row in s.state()["waiting"]]

        # the third meeting turns into the upper cell, which has no partner yet
        self.assertEqual(send(N1=[9] * 3, W1=[4] * 3), {"E1": [5, 5]})
        self.assertEqual(waiting(), [([1, 2, "N"], [5])])
        self.assertEqual(send(N2=[8] * 3, E2=[1] * 3), {"S2": [7, 7], "S1": [12]})
        self.assertEqual(send(N1=[9] * 2, W1=[4] * 2, N2=[8] * 2, E2=[1] * 2),
                         {"S1": [12], "W2": [12]})
        self.assertEqual({cell: link[:2] for (cell, _), link in s.grid.links.items()},
                         {(1, 1): (5, 5), (2, 2): (5, 5), (1, 2): (3, 3)})
        # with expiry off, a value left waiting joins whatever comes much later
        send(N1=[100], W1=[1])
        self.assertEqual(waiting(), [([1, 2, "N"], [99])])
        self.assertEqual(send(N2=[8], E2=[1]), {"W2": [106]})

    def test_a_waiting_value_expires_after_other_arrivals(self):
        def cell(expire):
            g = Grid(1, 1, expire=expire)
            g.set_rule((0, 0), "NW", op="add", out=("E",))
            g.set_rule((0, 0), "S", out=())
            return g

        def send(g, *items):
            for side, value in items:
                g.inject((0, 0), side, value)
                g.run()

        g = cell(3)
        send(g, ("N", 99), ("S", 0), ("S", 0))
        send(g, ("W", 1))                       # in time: it takes it
        self.assertEqual([o[3] for o in g.outputs], [100])
        g = cell(3)
        send(g, ("N", 99), ("S", 0), ("S", 0), ("S", 0))
        self.assertEqual((g.waiting, g.born, g.expired), ({}, {}, 1))
        self.assertEqual(g.events[-1].expired, (("N", 99),))
        send(g, ("W", 1))                       # nothing left to take
        self.assertEqual(g.outputs, [])

    def test_same_side_arrivals_age_the_older_ones(self):
        g = Grid(1, 1, expire=2)
        g.set_rule((0, 0), "NW", out=("E",))
        for value in (1, 2, 3, 4):
            g.inject((0, 0), "N", value)
            g.run()
        self.assertEqual([v for _, v in g.waiting[(0, 0)]["N"]], [3, 4])

    def test_quiet_or_no_expiry_keeps_waiting_values(self):
        for expire, others in ((1, 0), (0, 50)):
            g = Grid(1, 1, expire=expire)
            g.set_rule((0, 0), "NW", out=("E",))
            g.set_rule((0, 0), "S", out=())
            g.inject((0, 0), "N", 7)
            g.run()
            for _ in range(others):
                g.inject((0, 0), "S", 0)
                g.run()
            for _ in range(50):
                g.step()
            self.assertEqual(len(g.waiting[(0, 0)]["N"]), 1)

    def test_expiry_is_kept_saved_and_not_on_the_board(self):
        s = Session()
        s.load(EXAMPLES["two levels"])
        self.assertEqual(s.grid.expire, 0)
        s.resize(4, 4, "path", 16, "3")
        s.resize(4, 4, "path")
        self.assertEqual(s.grid.expire, 3)
        self.assertTrue(any("expire" in p for p in s.board_check()))
        t = Session()
        t.load(json.loads(json.dumps(s.save())))
        self.assertEqual(t.grid.expire, 3)
        with self.assertRaises(ValueError):
            s.resize(4, 4, "path", 16, -1)

    def test_edges_say_which_cell_they_feed(self):
        s = Session()
        s.load(EXAMPLES["two levels"])
        self.assertEqual(s.feeds(), {"N1": [1, 1], "W1": [1, 1],
                                     "N2": [2, 2], "E2": [2, 2]})
        s.load(EXAMPLES["learning link"])
        self.assertEqual(s.feeds(), {n: [1, 1] for n in ("N1", "E1", "S1", "W1")})

    def test_names_web_and_saving(self):
        s = Session()
        s.load(EXAMPLES["learning link"])
        s.set_context("door = 9\nkey = 4")
        s.set_web_rules(0, 7, 1)   # save at the first meeting, so the web is live
        s.queue("N1", ["door", "DOOR"])
        s.queue("W1", ["key", 4])
        s.run()
        self.assertEqual(s.web, {("door", "key"): [2, 2]})
        self.assertEqual(s.state()["names"], {9: "door", 4: "key"})
        data = json.loads(json.dumps(s.save()))
        t = Session()
        t.load(data)
        self.assertEqual((t.names, t.web), (s.names, s.web))
        # the numbers are unchanged underneath: change the table, keep the web
        s.set_context("gate = 9")
        self.assertEqual(s.web, {("door", "key"): [2, 2]})
        self.assertEqual([w["dormant"] for w in s.web_list()], [True])
        s.set_context("door = 9")
        self.assertEqual([w["dormant"] for w in s.web_list()], [True])  # key is gone
        s.set_context("door = 9\nkey = 4")
        self.assertEqual([w["dormant"] for w in s.web_list()], [False])
        s.resize(4, 4, "path")
        self.assertEqual((len(s.names), len(s.web)), (2, 1))
        s.forget()
        self.assertEqual((len(s.names), s.web), (2, {}))
        for bad in ("a = 1\nb = 1", "a = 1\nA = 2", "7 = 1", "x", "x = 300"):
            with self.assertRaises(ValueError):
                s.set_context(bad)
        self.assertEqual(len(s.names), 2)

    def test_the_web_starts_new_links(self):
        s = Session()
        s.load(EXAMPLES["learning link"])
        s.set_context("door = 9\nkey = 4")
        for _ in range(3):
            s.queue("N1", ["door"]); s.queue("W1", ["key"]); s.run()
        self.assertEqual(s.web[("door", "key")], [3, 3])
        # a fresh cell (links wiped, web kept) starts from what the web knows
        s.grid.links = {}
        s.queue("N1", ["door"]); s.queue("W1", ["key"]); s.run()
        link = [v for k, v in s.grid.links.items()][0]
        self.assertEqual(link[:2], (4, 4))
        # an unknown pair starts from nothing
        s.grid.links = {}
        s.queue("N1", ["key"]); s.queue("W1", ["door"]); s.run()
        self.assertEqual([v[:2] for v in s.grid.links.values()], [(1, -1)])

    def test_web_fades_and_dormant_links_do_not(self):
        s = Session()
        s.load(EXAMPLES["learning link"])
        s.set_context("door = 9\nkey = 4\nlatch = 5")
        s.set_web_rules(2, 7)
        s.web = {("door", "latch"): [2, 1], ("door", "gate"): [2, 1]}  # gate has no number: waiting
        for _ in range(4):   # four joins of door+key, none of them door+latch
            s.queue("N1", ["door"]); s.queue("W1", ["key"]); s.run()
        self.assertEqual(s.web[("door", "key")][0], 4)
        self.assertNotIn(("door", "latch"), s.web)        # faded out after two steps of two joins
        self.assertEqual(s.web[("door", "gate")], [2, 1])  # dormant: untouched
        for bad in ((16, 0), (0, 8), (-1, 0)):
            with self.assertRaises(ValueError):
                s.set_web_rules(*bad)
        data = json.loads(json.dumps(s.save()))
        t = Session(); t.load(data)
        self.assertEqual((t.web_fade, t.seed_cap), (2, 7))

    def test_a_wrong_seed_is_corrected_by_use(self):
        s = Session()
        s.load(EXAMPLES["learning link"])
        s.set_context("door = 9\nkey = 4")
        s.web = {("door", "key"): [7, 7]}     # the old context: door then key is strongly positive
        s.set_context("door = 4\nkey = 9")   # new table: same names, numbers swapped, so it now gives a negative
        s.set_web_rules(0, 2)                 # seeds start at strength 2 only, so they cannot steer yet
        s.queue("N1", ["door"]); s.queue("W1", ["key"]); s.run()
        self.assertEqual(list(s.grid.links.values())[0][:2], (3, 6))   # seeded (2, +7), one contrary use
        self.assertEqual(s.web[("door", "key")], [7, 6])
        s.grid.links = {}                                              # a wiped cell starts from the web again
        s.queue("N1", ["door"]); s.queue("W1", ["key"]); s.run()
        self.assertEqual(list(s.grid.links.values())[0][:2], (3, 5))

    def test_a_carried_over_web_changes_where_traffic_goes(self):
        def second_day(web, numbers):
            s = Session()
            s.load(EXAMPLES["learning link"])
            s.set_context("door = 9\nkey = 4")
            s.set_web_rules(0, 7)
            for _ in range(5):                     # day one: the cell learns door-then-key
                s.queue("N1", ["door"]); s.queue("W1", ["key"]); s.run()
            s.grid.links = {}                      # day two: new cells, the table may differ
            if not web:
                s.web, s.pending = {}, {}
            s.set_context(numbers)
            s.outputs = {}
            s.queue("N1", ["door"]); s.queue("W1", ["key"]); s.run()
            return sorted(s.outputs), s.history[-1]["way"]
        self.assertEqual(second_day(True, "door = 9\nkey = 4"), (["S1", "W1"], 1))    # turned
        self.assertEqual(second_day(False, "door = 9\nkey = 4"), (["E1", "S1"], 0))   # straight
        # the web is kept by name: other numbers for the same meanings still turn
        self.assertEqual(second_day(True, "door = 30\nkey = 2"), (["S1", "W1"], 1))
        self.assertEqual(second_day(False, "door = 30\nkey = 2"), (["E1", "S1"], 0))

    def test_the_web_example_loads_and_turns_at_once(self):
        s = Session()
        s.load(EXAMPLES["web carries over"])
        self.assertEqual((len(s.names), len(s.web)), (2, 1))
        s.queue("N1", ["door"]); s.queue("W1", ["key"]); s.run()
        self.assertEqual(s.history[-1]["way"], 1)
        s.forget()
        s.queue("N1", ["door"]); s.queue("W1", ["key"]); s.run()
        self.assertEqual(s.history[-1]["way"], 0)

    def test_the_web_is_saved_at_set_points(self):
        from vm.server import act
        def pairs(s, n):
            for _ in range(n):
                s.queue("N1", ["door"]); s.queue("W1", ["key"]); s.run()
        s = Session()
        s.load(EXAMPLES["learning link"])
        s.set_context("door = 9\nkey = 4")
        s.set_web_rules(0, 7, 3)                 # saved to the web at strength 3
        pairs(s, 2)
        self.assertEqual(s.web, {})              # still only a live tally
        self.assertEqual((s.pending, s.unsaved()), ({("door", "key"): [2, 2]}, 1))
        self.assertEqual(s.state()["unsaved"], 1)
        listed = s.web_list()[0]
        self.assertEqual((listed["saved"], listed["live"]), (False, 2))
        pairs(s, 1)                              # strength 3: saved on its own, nobody pressing anything
        self.assertEqual(s.web, {("door", "key"): [3, 3]})
        self.assertEqual(s.unsaved(), 0)
        # a fast run with no pauses captures it as well
        f = Session()
        f.load(EXAMPLES["learning link"])
        f.set_context("door = 9\nkey = 4")
        f.queue("N1", ["door"] * 6); f.queue("W1", ["key"] * 6)
        f.run()
        self.assertEqual(f.web[("door", "key")][0], 6)
        # by hand only: 0 never saves on its own, the button does
        h = Session()
        h.load(EXAMPLES["learning link"])
        h.set_context("door = 9\nkey = 4")
        h.set_web_rules(0, 7, 0)
        pairs(h, 5)
        self.assertEqual(h.web, {})
        act(h, "/commit", {})
        self.assertEqual(h.web, {("door", "key"): [5, 5]})
        # a table change and a file save are set points too
        c = Session()
        c.load(EXAMPLES["learning link"])
        c.set_context("door = 9\nkey = 4")
        c.set_web_rules(0, 7, 0)
        pairs(c, 2)
        c.set_context("door = 9")
        self.assertEqual(c.web, {("door", "key"): [2, 2]})
        d = Session()
        d.load(EXAMPLES["learning link"])
        d.set_context("door = 9\nkey = 4")
        d.set_web_rules(0, 7, 0)
        pairs(d, 2)
        saved = json.loads(json.dumps(d.save()))
        self.assertEqual(saved["context"]["web"], [["door", "key", 2, 2]])
        self.assertEqual(saved["context"]["commit"], 0)
        # forgetting clears the tally and the web; a faded-out link goes from both
        d.forget()
        self.assertEqual((d.web, d.pending), ({}, {}))
        with self.assertRaises(ValueError):
            d.set_web_rules(0, 7, 8)

    def test_stored_contexts_and_the_matcher(self):
        from fractions import Fraction
        s = Session()
        s.load(EXAMPLES["learning link"])
        s.set_web_rules(0, 7, 1)
        # context one: door and key; context two: door and boot
        s.set_context("door = 9\nkey = 4\nboot = 3")
        s.web = {("door", "key"): [6, 6]}
        s.store_context("house")
        s.switch_context("house")        # already in use: no harm
        s.web = {("door", "boot"): [6, 6], ("boot", "key"): [2, 2]}
        with self.assertRaises(ValueError):          # there is no such stored context
            s.switch_context("nowhere")
        s.store_context("car")
        # the traffic: door then key, twice
        s.clear_map()
        for _ in range(2):
            s.queue("N1", ["door"]); s.queue("W1", ["key"]); s.run()
        self.assertEqual(s.live_map, {("door", "key")})
        ranked = s.match()
        self.assertEqual([(m["name"], m["shared"], m["union"], m["best"]) for m in ranked],
                         [("house", 1, 1, True), ("car", 1, 3, False)])
        self.assertEqual(Fraction(ranked[0]["shared"], ranked[0]["union"]), 1)
        # the best match is not the one in use: switching swaps table and web
        s.switch_to_best()
        self.assertEqual(s.active, "house")
        self.assertEqual(list(s.web), [("door", "key")])
        self.assertNotIn(("door", "boot"), s.web)
        s.switch_context("car")          # what "house" learned stays in "house"
        s.switch_context("house")
        self.assertEqual(s.web[("door", "key")], [6, 6])
        # nothing in the map, or a tie: no clear best
        s.clear_map()
        with self.assertRaises(ValueError):
            s.switch_to_best()
        # saving to a file and loading it brings the library back
        data = json.loads(json.dumps(s.save()))
        t = Session()
        t.load(data)
        self.assertEqual(sorted(t.contexts), ["car", "house"])
        self.assertEqual(t.active, "house")
        # a current context with content but no name is protected from a switch
        u = Session()
        u.load(EXAMPLES["learning link"])
        u.contexts = {"x": {"names": [], "web": []}}
        u.set_context("door = 9")
        with self.assertRaises(ValueError):
            u.switch_context("x")
        self.assertEqual(u.names, {9: "door"})
        with self.assertRaises(ValueError):
            u.store_context("  ")
        u.store_context("mine")
        u.drop_context("mine")
        self.assertIsNone(u.active)

    def test_the_matcher_chooses_the_routing(self):
        s = Session()
        s.load(EXAMPLES["learning link"])
        s.set_web_rules(0, 7, 1)
        s.set_context("door = 9\nkey = 4\nboot = 3")
        s.web = {("door", "key"): [6, 6]}
        s.store_context("house")
        s.web = {("door", "boot"): [6, 6]}
        s.store_context("car")                       # "car" is now in use
        def one_pair(a, b):
            s.outputs = {}
            s.queue("N1", [a]); s.queue("W1", [b]); s.run()
            return s.history[-1]["way"]
        s.clear_map()
        s.grid.links = {}
        s.web = {("door", "boot"): [6, 6]}
        self.assertEqual(one_pair("door", "key"), 0)      # the car context knows nothing of door-key: straight
        s.grid.links = {}
        s.switch_to_best()                                # the live map is door-key: house matches
        self.assertEqual(s.active, "house")
        self.assertEqual(one_pair("door", "key"), 1)      # now it turns at once

    def test_steering_by_the_pairs_own_link(self):
        def ways(pair, seq, web=None):
            s = Session()
            s.load(EXAMPLES["learning link"])
            s.set_context("door = 9\nkey = 4")
            s.set_web_rules(0, 7, 1, pair)
            if web:
                s.web = web
            out = []
            for a, b in seq:
                s.queue("N1", [a]); s.queue("W1", [b]); s.run()
                out.append(s.history[-1]["way"])
            return out, s
        seq = [("door", "key")] * 4 + [("key", "door")] * 6 + [("door", "key")] * 2
        route, _ = ways(False, seq)
        pair, s = ways(True, seq)
        # by the route: key-then-door borrows door-then-key's lean, and door-then-key is pulled round
        self.assertEqual(route, [0, 0, 1, 1, 1, 1, 1, 0, -1, -1, -1, 0])
        # by the pair: each pair earns its own strength, then keeps its own direction
        self.assertEqual(pair, [0, 0, 1, 1, 0, 0, -1, -1, -1, -1, 1, 1])
        self.assertEqual(s.history[-1]["strength"], 6)        # the history shows the pair's own link
        # known to the web: no need to earn it
        known = {("door", "key"): [7, 7], ("key", "door"): [7, -8]}
        self.assertEqual(ways(False, seq[3:5], known)[0], [1, 1])
        self.assertEqual(ways(True, seq[3:5], known)[0], [1, -1])
        # the setting is saved with the context, and counting the pairs does not depend on it
        data = json.loads(json.dumps(s.save()))
        t = Session(); t.load(data)
        self.assertTrue(t.pair_steer)
        self.assertEqual(ways(False, seq)[1].pending, ways(True, seq)[1].pending)

    def test_pair_slots_in_the_cell(self):
        def cell(slots, tag, policy, seq):
            s = Session()
            s.load(EXAMPLES["learning link"])
            g = s.grid
            g.pair_slots, g.pair_tag, g.pair_policy = slots, tag, policy
            ways = []
            for a, b in seq:
                s.queue("N1", [a]); s.queue("W1", [b]); s.run()
                e = [x for x in g.events if x.link and x.note == "joins"][-1]
                ways.append(turning(e.rule, e.result, e.link[1]))
            return ways, g, s
        # with plenty of slots a cell steers like the name-keyed pair link did
        seq = [(9, 4)] * 4 + [(4, 9)] * 6 + [(9, 4)] * 2
        ways, g, _ = cell(1024, 16, "age", seq)
        self.assertEqual(ways, [0, 0, 1, 1, 0, 0, -1, -1, -1, -1, 1, 1])
        self.assertEqual(g.slot_clashes, 0)
        # one slot, whole-pair tag, "age": a newcomer weakens the resident until it fades out
        ways, g, _ = cell(1, 16, "age", [(9, 4)] * 3 + [(4, 9)] * 3)
        self.assertEqual((g.slot_clashes, g.slot_lost), (3, 2))
        self.assertEqual(list(g.pair_table[(1, 1)].values())[0][1:], [1, -1])   # (4,9) holds it, strength 1, lean -1
        self.assertEqual(ways[3:5], [0, 0])                                     # the newcomer went straight meanwhile
        # "steal": the newcomer takes the slot at once
        ways, g, _ = cell(1, 16, "steal", [(9, 4)] * 3 + [(4, 9)] * 3)
        self.assertEqual((g.slot_clashes, g.slot_lost), (1, 0))
        # no tag: pairs share a slot without noticing, so there is never a clash
        ways, g, _ = cell(1, 0, "age", [(9, 4)] * 3 + [(4, 9)] * 3)
        self.assertEqual(g.slot_clashes, 0)
        # off by default, and forgetting clears the table
        _, g, s = cell(0, 8, "age", [(9, 4)] * 3)
        self.assertEqual(g.pair_table, {})
        g.pair_slots = 16
        s.queue("N1", [9]); s.queue("W1", [4]); s.run()
        self.assertTrue(g.pair_table)
        s.forget()
        self.assertEqual(g.pair_table, {})

    def test_a_cell_can_have_its_own_expiry(self):
        def waiting_after(cell_expire, grid_wide):
            g = Grid(2, 1, expire=grid_wide)
            for cell, pair in (((0, 0), "NW"), ((1, 0), "NE")):
                for order in (pair, pair[::-1]):
                    g.set_rule(cell, order, op="sub", out="opposite")
                g.set_rule(cell, "S", op="pass", out="opposite")
            g.cell_expire = cell_expire
            for cell, first in (((0, 0), "N"), ((1, 0), "N")):
                g.inject(cell, first, 99)
                g.step()
                for _ in range(3):            # three other arrivals at each cell
                    g.inject(cell, "S", 1)
                    g.step()
            return {c: [v for _, v in q] for c, qs in g.waiting.items() for q in qs.values()}, g.expired
        # grid-wide 5: both keep the waiting 99; cell (0,0) with its own 2: it is dropped there only
        self.assertEqual(waiting_after({}, 5), ({(0, 0): [99], (1, 0): [99]}, 0))
        self.assertEqual(waiting_after({(0, 0): 2}, 5), ({(1, 0): [99]}, 1))
        # its own 0 means never, even when the grid-wide number would drop it
        self.assertEqual(waiting_after({(0, 0): 0}, 2), ({(0, 0): [99]}, 1))
        s = Session()
        s.set_cell_expire(1, 1, 4)
        self.assertEqual(s.state()["cell_expire"], [[1, 1, 4]])
        self.assertTrue(any("expire" in p for p in s.board_check()))
        data = json.loads(json.dumps(s.save()))
        t = Session(); t.load(data)
        self.assertEqual(t.grid.cell_expire, {(1, 1): 4})
        t.resize(2, 2, "path")                      # a cell that is still there keeps its own number
        self.assertEqual(t.grid.cell_expire, {(1, 1): 4})
        t.resize(1, 1, "path")
        self.assertEqual(t.grid.cell_expire, {})
        s.set_cell_expire(1, 1, "")
        self.assertEqual(s.grid.cell_expire, {})
        for bad in ((9, 9, 1), (0, 0, 256), (0, 0, -1)):
            with self.assertRaises(ValueError):
                s.set_cell_expire(*bad)

    def test_the_server_accepts_names_in_the_edge_boxes(self):
        from vm.server import act
        s = Session()
        s.load(EXAMPLES["learning link"])
        act(s, "/context", {"table": "door = 9"})
        act(s, "/send", {"inputs": {"N1": ["door"]}})
        self.assertEqual(s.queues, {"N1": [9]})
        with self.assertRaises(ValueError):
            act(s, "/send", {"inputs": {"N1": ["nope"]}})

    def test_bad_settings_refused(self):
        for kw in ({"link": 8}, {"link": -1}, {"link": 2, "turn": True},
                   {"link": 2, "fade": 16}, {"fade": 2}):
            with self.assertRaises(ValueError):
                Grid(1, 1).set_rule((0, 0), "N", **kw)

    def test_the_pair_board_can_take_links(self):
        s = Session()
        s.load(EXAMPLES["learning link"])
        self.assertEqual(s.board_check(), [])


if __name__ == "__main__":
    unittest.main()


class MatcherScoreTests(unittest.TestCase):
    def _two(self, web_a, web_b):
        s = Session()
        s.load(EXAMPLES["learning link"])
        s.set_web_rules(0, 7, 0)             # no automatic save points
        s.set_context("door = 9\nkey = 4\nboot = 3")
        s.web = web_a
        s.store_context("a")
        s.web = web_b
        s.store_context("b")
        return s

    def test_a_tie_is_no_clear_best(self):
        s = self._two({("door", "key"): [4, 4]}, {("door", "key"): [4, 4]})
        s.live_map = {("door", "key")}
        ranked = s.match()
        self.assertEqual(ranked[0]["score"], ranked[1]["score"])
        self.assertFalse(any(m["best"] for m in ranked))

    def test_a_small_lead_is_not_enough_but_a_big_one_is(self):
        # b also knows another pair, so door-key is a little less of what it has seen: a small lead
        s = self._two({("door", "key"): [4, 4]}, {("door", "key"): [4, 4], ("key", "boot"): [3, 4]})
        s.live_map = {("door", "key")}
        self.assertFalse(any(m["best"] for m in s.match()))
        # b has seen door-key once and a lot of other things: a clear lead for a
        s = self._two({("door", "key"): [7, 4]},
                      {("door", "key"): [1, 4], ("key", "boot"): [7, 4], ("boot", "door"): [7, 4]})
        s.live_map = {("door", "key")}
        ranked = s.match()
        self.assertEqual((ranked[0]["name"], ranked[0]["best"]), ("a", True))

    def test_a_bigger_web_gets_no_free_points(self):
        big = {("door", "key"): [3, 4], ("key", "boot"): [3, 4], ("boot", "door"): [3, 4],
               ("boot", "key"): [3, 4], ("key", "door"): [3, 4]}
        s = self._two({("door", "key"): [3, 4]}, big)
        s.live_map = {("door", "key")}
        ranked = {m["name"]: m for m in s.match()}
        self.assertGreater(ranked["a"]["score"], ranked["b"]["score"])
