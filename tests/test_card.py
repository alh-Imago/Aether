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
