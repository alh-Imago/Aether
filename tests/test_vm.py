import re
from pathlib import Path
import json
import threading
import unittest
import urllib.error
import urllib.request

from vm.examples import EXAMPLES
from vm.server import make_server
from vm.session import Session


class SessionTests(unittest.TestCase):
    def load(self, name):
        s = Session()
        s.load(EXAMPLES[name])
        return s

    def values(self, s, edge):
        return [v for _, v in s.outputs.get(edge, [])]

    def test_two_inputs_order_changes_the_answer(self):
        s = self.load("held value (can run with 0)")
        s.queue("N1", [10])
        s.run()
        s.queue("W1", [5])
        s.run()
        self.assertEqual(self.values(s, "E1"), [15])
        s.reset()
        s.queue("W1", [5])
        s.run()
        s.queue("N1", [10])
        s.run()
        self.assertEqual(self.values(s, "E1"), [5])

    def test_shared_road_splits_by_history(self):
        s = self.load("shared road")
        s.queue("N0", [1, 1])
        s.queue("W0", [2, 2])
        s.run()
        self.assertEqual(self.values(s, "E0"), [1, 1])
        self.assertEqual(self.values(s, "N3"), [2, 2])

    def test_running_total(self):
        s = self.load("running total")
        s.queue("W2", [1, 2, 3])
        s.run()
        self.assertEqual(self.values(s, "E2"), [1, 3, 6])

    def test_scopes(self):
        for scope, count in (("cell", 1), ("row", 4), ("column", 3), ("all", 12)):
            s = Session(4, 3)
            s.set_rule((1, 2), scope, {"port": "W", "out": ["E"]})
            self.assertEqual(len(s.rule_list()), count, scope)

    def test_copy_cell_and_delete(self):
        s = Session()
        s.set_rule((0, 0), "cell", {"port": "W", "out": ["E"]})
        s.copy_cell((0, 0), "all")
        self.assertEqual(len(s.rule_list()), 16)
        s.delete_rule((0, 0), "all", "W", "*")
        self.assertEqual(s.rule_list(), [])

    def test_bad_values_refused(self):
        s = Session()
        for call in (lambda: s.queue("W0", [256]), lambda: s.queue("Q9", [1]),
                     lambda: s.set_rule((9, 9), "all", {"port": "N"}),
                     lambda: s.set_rule((0, 0), "cell", {"port": "N", "k": 999}),
                     lambda: s.new(13, 4, "path")):
            with self.assertRaises(ValueError):
                call()
        self.assertEqual((s.rule_list(), s.queues), ([], {}))

    def test_resize_drops_what_does_not_fit(self):
        s = self.load("shared road")
        self.assertEqual(s.resize(4, 4, "none"), 2)   # the two history rules
        self.assertEqual(s.resize(2, 1, "none"), 1)   # the cell now off the grid

    def test_save_and_load(self):
        s = self.load("held value (can run with 0)")
        t = Session()
        t.load(json.loads(json.dumps(s.save())))
        self.assertEqual(t.save(), s.save())

    def test_loop_is_noticed(self):
        s = Session(2, 1)
        s.set_rule((0, 0), "cell", {"port": "W", "out": ["E"]})
        s.set_rule((0, 0), "cell", {"port": "E", "out": ["E"]})
        s.set_rule((1, 0), "cell", {"port": "W", "out": ["W"]})
        s.queue("W0", [1])
        self.assertFalse(s.run(50))

    def test_board_check(self):
        for name in EXAMPLES:
            self.assertEqual(self.load(name).board_check(), [], name)
        self.assertTrue(Session(6, 6).board_check())


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.server = make_server(0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def post(self, path, body, headers=None):
        req = urllib.request.Request(
            self.url + path, json.dumps(body).encode(),
            headers or {"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.load(r)

    def test_page_and_a_run(self):
        with urllib.request.urlopen(self.url + "/") as r:
            self.assertIn(b"<title>Aether</title>", r.read())
        self.post("/example", {"name": "running total"})
        self.post("/send", {"inputs": {"W2": ["4", "5"]}})
        state = self.post("/run", {})["state"]
        self.assertEqual([v for _, v in state["outputs"]["E2"]], [4, 9])

    def test_context_and_job_files_go_through_the_server(self):
        self.post("/example", {"name": "web carries over"})
        out = self.post("/exportcontext", {})["result"]
        self.assertEqual((out["format"], out["names"]), ("aether-context", [["key", 4], ["door", 9]]))
        out["name"] = "copy"
        self.assertEqual(self.post("/importcontext", {"context": out})["note"], "stored context 'copy'")
        reply = self.post("/job", {"job": {"format": "aether-job", "version": 1, "id": "j", "context": "copy",
                                           "streams": [{"id": "s", "tokens": ["door", "key"]}]}})["result"]
        self.assertEqual((reply["format"], reply["streams"][0]["pairs"][0][:2]), ("aether-reply", ["door", "key"]))
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post("/job", {"job": {"format": "aether-job", "version": 9, "streams": []}})
        self.assertEqual(caught.exception.code, 400)

    def test_watchdog_flags_reach_the_host_and_clear(self):
        self.post("/resize", {"width": 1, "height": 1, "mode": "path", "depth": 2, "expire": 0, "full": "wait"})
        self.post("/rule", {"cell": [0, 0], "scope": "cell", "rule": {"port": "NW", "op": "add", "k": 0, "out": ["E"]}})
        state = self.post("/watchdog", {"ticks": "2"})["state"]
        self.assertEqual(state["watchdog"], 2)
        self.post("/send", {"inputs": {"N0": ["1", "2", "3", "4"]}})
        state = self.post("/run", {})["state"]
        self.assertTrue(state["stalled"])
        self.assertEqual([e[1] for e in state["errors"]], [1])
        self.assertEqual(self.post("/clearerrors", {})["state"]["errors"], [])
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post("/watchdog", {"ticks": "999"})
        self.assertEqual(caught.exception.code, 400)
        caught.exception.close()

    def test_errors_and_foreign_requests(self):
        for args, code in (
                (("/send", {"inputs": {"W0": ["x"]}}), 400),
                (("/nothing", {}), 400),
                (("/step", {}, {"Content-Type": "text/plain"}), 403),
                (("/step", {}, {"Content-Type": "application/json",
                                "Host": "evil.example"}), 403)):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.post(*args)
            self.assertEqual(caught.exception.code, code)
            caught.exception.close()


class PageTests(unittest.TestCase):
    def test_no_id_is_used_twice(self):
        page = (Path(__file__).parent.parent / "vm" / "index.html").read_text()
        ids = re.findall(r'\sid="([^"]+)"', page)
        self.assertEqual(sorted(ids), sorted(set(ids)))


if __name__ == "__main__":
    unittest.main()
