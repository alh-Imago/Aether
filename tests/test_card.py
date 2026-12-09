import json
import threading
import unittest
import urllib.error
import urllib.request

from tests.fake_board import FakeBoard
from tests import fake_board  # noqa: F401
from vm import cli
from vm.card import Card
from vm.commands import act
from vm.examples import EXAMPLES
from vm.server import make_server
from vm.session import Session


def setup(example, **kw):
    s = Session(**kw)
    act(s, "/example", {"name": example})
    board = FakeBoard(s)
    return s, board, Card(board)


def values(session, edge):
    return [v for _, v in session.outputs.get(edge, [])]


class CardTests(unittest.TestCase):
    def test_values_run_on_the_card_and_come_back_as_outputs(self):
        s, board, card = setup("running total")
        act(s, "/send", {"inputs": {"W2": ["1", "2", "3", "250"]}}, card)
        self.assertIsNone(act(s, "/run", {}, card))
        self.assertEqual(values(s, "E2"), [1, 3, 6, 0])        # a byte wraps: 250 + 6 = 256
        self.assertEqual(s.queues, {})
        sim = Session()
        act(sim, "/example", {"name": "running total"})
        act(sim, "/send", {"inputs": {"W2": ["1", "2", "3", "250"]}})
        act(sim, "/run", {})
        self.assertEqual(values(s, "E2"), values(sim, "E2"))

    def test_rules_go_to_the_card_once_and_again_when_they_change(self):
        s, board, card = setup("running total")
        for _ in range(2):
            act(s, "/send", {"inputs": {"W2": ["1"]}}, card)
            act(s, "/run", {}, card)
        self.assertEqual(board.loads, 1)
        act(s, "/rule", {"cell": [0, 0], "scope": "cell", "rule": {"port": "N", "out": ["S"]}}, card)
        act(s, "/send", {"inputs": {"W2": ["1"]}}, card)
        act(s, "/run", {}, card)
        self.assertEqual(board.loads, 2)

    def test_links_are_read_back_like_the_simulator_has_them(self):
        s, board, card = setup("learning link")
        sends = {"N1": ["9"] * 3, "W1": ["4"] * 3}
        act(s, "/send", {"inputs": sends}, card)
        act(s, "/run", {}, card)
        sim = Session()
        act(sim, "/example", {"name": "learning link"})
        for n, v in zip(sends["N1"], sends["W1"]):
            act(sim, "/send", {"inputs": {"N1": [n]}})
            act(sim, "/run", {})
            act(sim, "/send", {"inputs": {"W1": [v]}})
            act(sim, "/run", {})
        self.assertTrue(s.grid.links)
        self.assertEqual(s.grid.links, sim.grid.links)

    def test_a_setup_the_board_cannot_take_is_refused_with_the_reason(self):
        s = Session(6, 6)
        with self.assertRaises(ValueError) as e:
            Card(FakeBoard(s)).load(s)
        self.assertIn("cannot go on the card", str(e.exception))

    def test_watchdog_flags_and_clearing(self):
        s, board, card = setup("learning link")
        act(s, "/resize", {"width": 4, "height": 4, "mode": "path", "depth": 2, "expire": 0, "full": "wait"}, card)
        act(s, "/rule", {"cell": [0, 0], "scope": "cell", "rule": {"port": "NW", "op": "add", "k": 0, "out": ["E"]}}, card)
        act(s, "/watchdog", {"ticks": "2"}, card)
        self.assertEqual((board.limit, s.watchdog), (2, 2))
        act(s, "/send", {"inputs": {"N0": ["1", "2", "3", "4", "5", "6"]}}, card)
        note = act(s, "/run", {}, card)
        self.assertIn("stalled", note)
        self.assertEqual([(code, cell) for _, code, cell, _ in s.grid.errors], [(1, (0, 0))])
        act(s, "/clearerrors", {}, card)
        self.assertEqual((s.grid.errors, board.flagged), ([], set()))
        for body, reason in [({"ticks": "9"}, "0 (off) to 3"), ({"ticks": "1", "x": 1, "y": 1}, "one watchdog")]:
            with self.assertRaises(ValueError) as e:
                act(s, "/watchdog", body, card)
            self.assertIn(reason, str(e.exception))

    def test_a_reload_keeps_the_watchdog_setting(self):
        s, board, card = setup("running total")
        act(s, "/watchdog", {"ticks": "3"}, card)
        act(s, "/rule", {"cell": [0, 0], "scope": "cell", "rule": {"port": "N", "out": ["S"]}}, card)
        act(s, "/send", {"inputs": {"W2": ["1"]}}, card)
        act(s, "/run", {}, card)
        self.assertEqual(board.limit, 3)


class OlderBuildTests(unittest.TestCase):
    def test_a_build_without_the_watchdog_runs_and_says_so(self):
        s = Session()
        act(s, "/example", {"name": "running total"})
        board = FakeBoard(s, watch=False)
        card = Card(board)                           # must not hang on the flag read
        self.assertFalse(card.has_flags)
        act(s, "/send", {"inputs": {"W2": ["4", "5"]}}, card)
        self.assertIsNone(act(s, "/run", {}, card))
        self.assertEqual(values(s, "E2"), [4, 9])
        act(s, "/watchdog", {"ticks": "0"}, card)    # off is fine
        act(s, "/clearerrors", {}, card)
        with self.assertRaises(ValueError) as e:
            act(s, "/watchdog", {"ticks": "2"}, card)
        self.assertIn("WATCH=1", str(e.exception))
        self.assertIn("not in this build", card.status(s))
        self.assertNotIn("D", board.sent)


class StrayBytesTests(unittest.TestCase):
    def test_leftovers_from_the_board_are_cleared_before_a_reload(self):
        s, board, card = setup("running total")
        act(s, "/send", {"inputs": {"W2": ["1"]}}, card)
        act(s, "/run", {}, card)
        board.outbuf += b"\x6f\x01\x02"             # a late output packet nobody read
        card.stale = True
        act(s, "/send", {"inputs": {"W2": ["2"]}}, card)
        act(s, "/run", {}, card)
        self.assertEqual(card.stray, 3)
        self.assertEqual(values(s, "E2")[-1], 2)
        self.assertIn("3 stray", card.status(s))

    def test_a_wrong_reply_to_reset_says_what_arrived(self):
        s, board, card = setup("running total")
        card.drain()
        board.do_R = lambda _: setattr(board, "outbuf", board.outbuf + b"qz")
        with self.assertRaises(RuntimeError) as e:
            card.reset()
        self.assertIn("71 7a", str(e.exception))


class CardCommandLineTests(unittest.TestCase):
    def go(self, s, board_card, *lines):
        env, out = {"card": board_card, "use": True}, []
        import shlex
        for line in lines:
            for part in cli._split(shlex.split(line)):
                cli.run_command(s, part, out.append, env)
        return "\n".join(out), env

    def test_commands_go_to_the_card_when_it_is_the_target(self):
        s, board, card = setup("running total")
        out, env = self.go(s, card, "send W2=4,5 + run + show outputs")
        self.assertIn("E2: #4 #9", out)
        self.assertEqual(board.loads, 1)
        out, env = self.go(s, card, "target sim + send W2=1 + run + show outputs")
        self.assertEqual(board.loads, 1)                        # the second run did not touch the card
        self.assertFalse(env["use"])

    def test_check_compares_the_card_with_the_simulator(self):
        s, board, card = setup("learning link")
        out, _ = self.go(s, card, "send N1=9,9,9 W1=4,4,4 + card check")
        self.assertTrue(out.endswith("SAME"), out)

    def test_no_card_is_a_clear_error(self):
        with self.assertRaises(ValueError) as e:
            cli.run_command(Session(), ["target", "card"], print, {})
        self.assertIn("card connect", str(e.exception))
        with self.assertRaises(ValueError):
            cli.run_command(Session(), ["card", "status"], print, {})

    def test_the_page_can_drive_the_card(self):
        s, board, card = setup("running total")
        server = make_server(0, s, card)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{server.server_address[1]}"
            post = lambda path, body: json.load(urllib.request.urlopen(urllib.request.Request(
                url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})))
            post("/send", {"inputs": {"W2": ["2", "3"]}})
            state = post("/run", {})["state"]
            self.assertEqual([v for _, v in state["outputs"]["E2"]], [2, 5])
            self.assertEqual(board.loads, 1)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()


class JobsOnTheCardTests(unittest.TestCase):
    def library(self):
        from vm import jobs
        s = Session()
        act(s, "/example", {"name": "learning link"})
        s.set_context("door = 9\nkey = 4\nboot = 3")
        s.web = {("door", "key"): [5, 3]}
        s.store_context("a")
        jobs.import_context(s, {"format": "aether-context", "version": 1, "name": "b",
                                "names": [["door", 9], ["key", 4], ["boot", 3]],
                                "web": [["key", "door", 7, -8], ["door", "key", 1, 1]]})
        return s

    def job(self, streams, **kw):
        return {"format": "aether-job", "version": 1, "id": "j", "context": "a",
                "streams": [{"id": f"s{i}", "tokens": t} for i, t in enumerate(streams)], **kw}

    def test_a_job_on_the_card_answers_as_on_the_simulator(self):
        from vm import jobs
        s = self.library()
        board = FakeBoard(s)
        card = Card(board)
        job = self.job([["door", "key", "boot"], ["key", "door"], ["door", "lock", "key"]])
        on_sim = jobs.run_job(s, job)
        on_card = jobs.run_job(s, job, card=card)
        for a, b in zip(on_sim["streams"], on_card["streams"]):
            # the pairs and the scores agree; a pair's strength and lean on the card are the web's own, not what
            # the cells made of it, so those two numbers are not compared
            self.assertEqual(([x[:2] + x[4:] for x in a["pairs"]], a["scores"], a["best"], a["unknown"]),
                             ([x[:2] + x[4:] for x in b["pairs"]], b["scores"], b["best"], b["unknown"]))
        self.assertTrue(all(x["finished"] and not x["stalled"] for x in on_card["streams"]))
        self.assertEqual(board.loads, 1)               # the rules went in once, each stream started with a reset
        self.assertEqual(board.sent.count("Q"), 3)     # and each stream was one burst with one Q
        self.assertEqual(s.queues, {})
        slow = Card(FakeBoard(s))
        slow.pipeline = False                          # a packet and an answer at a time, as before
        again = jobs.run_job(s, job, card=slow)
        self.assertEqual(slow.link.loads, 3)
        self.assertGreater(slow.link.sent.count("Q"), 3)
        for a, b in zip(on_card["streams"], again["streams"]):
            self.assertEqual((a["pairs"][:0], a["scores"], a["best"]), (b["pairs"][:0], b["scores"], b["best"]))

    def test_a_board_that_goes_quiet_in_a_burst_is_reported_and_the_job_goes_on(self):
        from vm import jobs
        s = self.library()
        board = FakeBoard(s)
        card = Card(board)
        quiet = board.do_Q
        board.do_Q = lambda _: None                    # never answers the Q
        reply = jobs.run_job(s, self.job([["door", "key", "boot"]]), card=card)
        self.assertTrue(reply["streams"][0]["stalled"])
        self.assertTrue(card.stale)                    # the rules will be sent again
        board.do_Q = quiet
        reply = jobs.run_job(s, self.job([["door", "key", "boot"]]), card=card)
        self.assertFalse(reply["streams"][0]["stalled"])

    def test_the_same_commands_reach_the_card_through_act(self):
        s = self.library()
        card = Card(FakeBoard(s))
        reply = act(s, "/job", {"job": self.job([["door", "key"]])}, card)
        self.assertEqual(reply["streams"][0]["pairs"][0][:2], ["door", "key"])

    def test_a_learning_job_is_refused_on_the_card(self):
        s = self.library()
        with self.assertRaises(ValueError) as e:
            act(s, "/job", {"job": self.job([["door", "key"]], learn=True)}, Card(FakeBoard(s)))
        self.assertIn("simulator", str(e.exception))

    def test_calibration_gives_the_same_on_the_card(self):
        s = self.library()
        streams = ([{"id": f"a{i}", "truth": "a", "tokens": ["door", "key"]} for i in range(12)]
                   + [{"id": f"b{i}", "truth": "b", "tokens": ["key", "door"]} for i in range(12)])
        job = {"format": "aether-job", "version": 1, "id": "c", "context": "a", "streams": streams}
        from vm import jobs
        sim_report = jobs.calibrate(s, [job])
        sim_cal = dict(s.calibration)
        s.calibration = None
        card_report = jobs.calibrate(s, [job], card=Card(FakeBoard(s)))
        self.assertEqual(card_report, sim_report)
        self.assertEqual(s.calibration, sim_cal)


class SmallCardTestScript(unittest.TestCase):
    def test_the_card_test_script_passes_against_the_stand_in(self):
        from examples import card_job_test
        lines = []
        self.assertTrue(card_job_test.run(lambda s: Card(FakeBoard(s)), streams=8, length=20, out=lines.append))
        self.assertIn("SAME", lines[-1])
