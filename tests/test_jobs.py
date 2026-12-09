import copy
import json
import unittest

from vm import jobs
from vm.examples import EXAMPLES
from vm.session import Session


def session():
    s = Session()
    s.load(EXAMPLES["learning link"])
    s.set_context("door = 9\nkey = 4\nboot = 3")
    s.web = {("door", "key"): [5, 3]}
    s.store_context("a")
    return s


def context(**changes):
    data = {"format": "aether-context", "version": 1, "name": "b",
            "names": [["door", 9], ["key", 4]], "web": [["key", "door", 4, -2]]}
    data.update(changes)
    return data


def job(*streams, **changes):
    data = {"format": "aether-job", "version": 1, "id": "t", "context": "a",
            "streams": [{"id": f"s{i}", "tokens": t} for i, t in enumerate(streams)]}
    data.update(changes)
    return data


class ContextFileTests(unittest.TestCase):
    def test_a_context_goes_out_and_comes_back_the_same(self):
        s = session()
        out = jobs.export_context(s, "a")
        self.assertEqual((out["format"], out["version"], out["name"]), ("aether-context", 1, "a"))
        self.assertEqual(json.loads(json.dumps(out)), out)
        other = Session()
        self.assertEqual(jobs.import_context(other, out), "a")
        self.assertEqual(other.contexts["a"], s.contexts["a"])
        self.assertEqual(jobs.import_context(other, out, name="copy"), "copy")

    def test_the_current_table_exports_too(self):
        s = session()
        self.assertEqual(jobs.export_context(s)["names"], [["boot", 3], ["key", 4], ["door", 9]])

    def test_a_bad_file_is_refused_with_a_reason(self):
        s = Session()
        bad = [(context(format="aether-job"), "not an aether-context"),
               (context(version=2), "version 2"),
               (context(names=[["door", 9], ["key", 9]]), "already means"),
               (context(names=[["door", 300]]), "does not fit a byte"),
               (context(web=[["key", "lock", 3, 0]]), "not in the table"),
               (context(web=[["key", "door", 0, 0]]), "out of range"),
               (context(web=[["key", "door", 8, 0]]), "out of range"),
               (context(web=[["key", "door", 3, 9]]), "out of range"),
               (context(web=[["key", "door", 3, 0], ["key", "door", 4, 0]]), "twice"),
               (context(web=[["key", "door", 3]]), "earlier, later, strength, lean"),
               (context(web=[["key", "door", 3.5, 0]]), "whole numbers"),
               ([], "not an aether-context")]
        for data, reason in bad:
            with self.assertRaises(ValueError, msg=reason) as e:
                jobs.import_context(s, data)
            self.assertIn(reason, str(e.exception))
        self.assertEqual(s.contexts, {})

    def test_a_name_in_use_needs_replace_and_the_active_one_is_left_alone(self):
        s = session()
        with self.assertRaises(ValueError):
            jobs.import_context(s, context(), name="a")
        with self.assertRaises(ValueError):
            jobs.import_context(s, context(), name="a", replace=True)   # it is the one in use
        s.contexts["b"] = {"names": [], "web": []}
        jobs.import_context(s, context(), replace=True)
        self.assertEqual(s.contexts["b"]["web"], [["key", "door", 4, -2]])


class JobTests(unittest.TestCase):
    def test_a_job_gives_a_reply_and_leaves_the_session_alone(self):
        s = session()
        before = (copy.deepcopy(s.contexts), copy.deepcopy(s.web), copy.deepcopy(s.pending), s.active)
        reply = jobs.run_job(s, job(["door", "key", "door", "key", "lock"], ["key", "boot"]))
        self.assertEqual((reply["format"], reply["context"], reply["learn"]), ("aether-reply", "a", False))
        x, y = reply["streams"]
        self.assertEqual(x["unknown"], [[4, "lock"]])
        self.assertEqual(x["tokens"], 5)
        self.assertEqual(x["pairs"][0][:2], ["door", "key"])
        self.assertTrue(x["pairs"][0][4])              # the context already knew door -> key
        self.assertFalse(y["pairs"][0][4])             # key -> boot is new to it
        self.assertTrue(x["finished"] and not x["stalled"] and x["errors"] == [] and x["orphans"] == [])
        self.assertEqual(json.loads(json.dumps(reply)), reply)
        self.assertEqual(before, (s.contexts, s.web, s.pending, s.active))

    def test_frozen_streams_do_not_depend_on_each_other(self):
        s = session()
        both = jobs.run_job(s, job(["door", "key", "door", "key"], ["key", "boot", "key", "boot"]))
        alone = jobs.run_job(s, job(["key", "boot", "key", "boot"]))
        self.assertEqual(both["streams"][1]["pairs"], alone["streams"][0]["pairs"])
        self.assertEqual(both["streams"][1]["scores"], alone["streams"][0]["scores"])

    def test_learning_keeps_what_the_streams_found(self):
        s = session()
        reply = jobs.run_job(s, job(["key", "boot", "key", "boot", "key", "boot"], learn=True))
        self.assertTrue(reply["learn"])
        learned = {(a, b): [st, ln] for a, b, st, ln in reply["learned"]["web"]}
        self.assertIn(("key", "boot"), learned)
        self.assertEqual(learned[("door", "key")], [5, 3])
        self.assertEqual({(a, b) for a, b, *_ in s.contexts["a"]["web"]}, set(learned))
        self.assertEqual(s.web, learned)               # "a" is the context in use, so it follows

    def test_a_whole_context_can_ride_in_the_job(self):
        s = session()
        reply = jobs.run_job(s, job(["door", "key", "door", "key"], context=context()))
        self.assertEqual(reply["context"], "b")
        self.assertIn("b", [n for n, _ in reply["streams"][0]["scores"]])
        self.assertNotIn("b", s.contexts)

    def test_the_better_context_comes_out_best(self):
        s = session()
        jobs.import_context(s, context(web=[["key", "door", 7, -8], ["door", "key", 1, 1]]))
        reply = jobs.run_job(s, job(["door", "key"], ["key", "door"]))     # one pair each
        self.assertEqual([r["best"] for r in reply["streams"]], ["a", "b"])

    def test_a_bad_job_is_refused_before_anything_runs(self):
        s = session()
        bad = [(job(["door"], version=3), "version 3"),
               (job(["door"], format="aether-context"), "not an aether-job"),
               (job(["door"], context="nope"), "no stored context"),
               (job(["door"], context=""), "needs a context"),
               (job(["door"], learn="yes"), "true or false"),
               (job(), "list of streams"),
               (job([]), "1 to 5000 tokens"),
               (job([1, 2]), "not a word"),
               (job(["door"], edges=["N1", "N1"]), "two different"),
               (job(["door"], edges=["N1", "Q9"]), "no edge"),
               ({**job(["door"]), "streams": [{"id": "a", "tokens": ["door"]}, {"id": "a", "tokens": ["key"]}]},
                "used twice")]
        for data, reason in bad:
            with self.assertRaises(ValueError, msg=reason) as e:
                jobs.run_job(s, data)
            self.assertIn(reason, str(e.exception))

    def test_a_grid_with_no_pair_cell_says_so(self):
        s = Session()
        s.set_context("door = 9\nkey = 4")
        s.store_context("a")
        with self.assertRaises(ValueError) as e:
            jobs.run_job(s, job(["door", "key"]))
        self.assertIn("no cell with a pair rule", str(e.exception))


if __name__ == "__main__":
    unittest.main()
