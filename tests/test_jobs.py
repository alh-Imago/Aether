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
               (context(version=3), "version 3"),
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
               (job([1.5]), "not a word"),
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


class CalibrationTests(unittest.TestCase):
    def library(self):
        s = session()
        jobs.import_context(s, context(web=[["key", "door", 7, -8], ["door", "key", 1, 1]]))
        return s

    def labelled(self, truth, tokens, n):
        return [{"id": f"{truth}{i}", "truth": truth, "tokens": tokens} for i in range(n)]

    def test_calibrating_stores_what_the_matcher_then_uses(self):
        s = self.library()
        j = {"format": "aether-job", "version": 1, "id": "c", "context": "a",
             "streams": self.labelled("a", ["door", "key"], 12) + self.labelled("b", ["key", "door"], 12)}
        report = jobs.calibrate(s, [j])
        self.assertEqual((report["streams"], report["accuracy_adjusted"]), (24, 1.0))
        self.assertIsNotNone(report["margin"])
        self.assertEqual((report["called"], report["right"]), (24, 24))
        self.assertEqual(set(s.calibration["offsets"]), {"a", "b"})
        # the stored offsets are the ones match() takes off
        s.live_map = {("door", "key")}
        calibrated = {m["name"]: m["score"] for m in s.match()}
        offsets = dict(s.calibration["offsets"])
        s.calibration = None
        plain = {m["name"]: m["score"] for m in s.match()}
        for name, off in offsets.items():
            self.assertAlmostEqual(calibrated[name], plain[name] - off, places=1)

    def test_strangers_make_the_margin_hold_back(self):
        s = self.library()
        known = self.labelled("a", ["door", "key"], 12) + self.labelled("b", ["key", "door"], 12)
        alien = self.labelled("none", ["door", "key"], 12)           # looks exactly like "a" but belongs to no context
        j = {"format": "aether-job", "version": 1, "id": "c", "context": "a", "streams": known + alien}
        report = jobs.calibrate(s, [j], target=0.9)
        self.assertEqual((report["strangers"], report["classes"]), (12, ["a", "b"]))
        self.assertEqual(report["accuracy_adjusted"], 1.0)         # of the 24 that belong to a context
        # strangers that look just like "a" get the same lead as "a", and a margin takes in every stream at its lead,
        # so no margin reaches the target and nothing is called (before the tie fix it called all 36, 12 wrongly)
        self.assertIsNone(report["margin"])
        self.assertEqual((report["called"], report["strangers_called"]), (0, 0))
        with self.assertRaises(ValueError):
            jobs.calibrate(s, [{**j, "streams": alien}], target=0.9)

    def test_a_stored_none_context_is_an_ordinary_class(self):
        s = self.library()
        jobs.import_context(s, context(web=[["key", "door", 1, 0]]), name="none")
        j = {"format": "aether-job", "version": 1, "id": "c", "context": "a",
             "streams": self.labelled("a", ["door", "key"], 12) + self.labelled("b", ["key", "door"], 12)
             + self.labelled("none", ["key", "door"], 6)}
        report = jobs.calibrate(s, [j], target=0.5)
        self.assertEqual(report["strangers"], 0)                     # "none" is stored, so these are not strangers
        self.assertEqual(report["classes"], ["a", "b", "none"])

    def test_stranger_offsets_count_strangers_as_a_class(self):
        s = self.library()
        known = self.labelled("a", ["door", "key"], 12) + self.labelled("b", ["key", "door"], 12)
        alien = self.labelled("none", ["door", "key"], 12)
        j = {"format": "aether-job", "version": 1, "id": "c", "context": "a", "streams": known + alien}
        jobs.calibrate(s, [j])
        plain = dict(s.calibration["offsets"])
        jobs.calibrate(s, [j], stranger_offsets=True)
        self.assertNotEqual(plain, s.calibration["offsets"])

    def test_the_matcher_holds_back_below_a_floor(self):
        s = self.library()
        s.live_map = {("door", "key")}
        score = {m["name"]: m["score"] for m in s.match()}["a"]
        s.calibration = {"offsets": {}, "margin": 0.0, "floor": score + 1, "target": 0.9, "streams": 1}
        self.assertFalse(any(m["best"] for m in s.match()))
        s.calibration["floor"] = score - 1
        self.assertEqual([m["name"] for m in s.match() if m["best"]], ["a"])

    def test_calibrating_with_a_floor_reports_it_and_only_with_strangers(self):
        s = self.library()
        known = self.labelled("a", ["door", "key"], 12) + self.labelled("b", ["key", "door"], 12)
        j = {"format": "aether-job", "version": 1, "id": "c", "context": "a", "streams": known}
        self.assertIsNone(jobs.calibrate(s, [j], use_floor=True)["floor"])        # no strangers: nothing to learn
        alien = self.labelled("none", ["x", "y"], 12)
        r = jobs.calibrate(s, [{**j, "streams": known + alien}], use_floor=True)
        self.assertIn("floor", r)
        self.assertEqual(r["strangers_called"], 0)

    def test_contexts_that_cannot_be_told_apart_call_no_clear_best(self):
        s = session()
        jobs.import_context(s, context(web=[["door", "key", 5, 3]]))       # the same web as "a"
        j = {"format": "aether-job", "version": 1, "id": "c", "context": "a",
             "streams": self.labelled("a", ["door", "key"], 12) + self.labelled("b", ["door", "key"], 12)}
        report = jobs.calibrate(s, [j], target=0.9)
        self.assertIsNone(report["margin"])
        s.live_map = {("door", "key")}
        self.assertFalse(any(m["best"] for m in s.match()))

    def test_calibration_needs_labels_streams_and_two_contexts(self):
        s = self.library()
        with self.assertRaises(ValueError) as e:
            jobs.calibrate(s, [job(["door", "key"])])
        self.assertIn("stored context", str(e.exception))             # no truth on the stream
        few = {"format": "aether-job", "version": 1, "id": "c", "context": "a",
               "streams": self.labelled("a", ["door", "key"], 5)}
        with self.assertRaises(ValueError) as e:
            jobs.calibrate(s, [few])
        self.assertIn("at least 20", str(e.exception))
        j = {"format": "aether-job", "version": 1, "id": "c", "context": "a",
             "streams": self.labelled("zzz", ["door", "key"], 25)}
        with self.assertRaises(ValueError) as e:
            jobs.calibrate(s, [j])
        self.assertIn("stored context", str(e.exception))
        with self.assertRaises(ValueError):
            jobs.calibrate(session(), [j])

    def test_calibration_is_saved_with_the_session_and_can_be_cleared(self):
        s = self.library()
        s.calibration = {"offsets": {"a": 0.5, "b": -0.5}, "margin": 3.0, "target": 0.9, "streams": 40}
        again = Session()
        again.load(s.save())
        self.assertEqual(again.calibration, s.calibration)
        bad = s.save()
        bad["context"]["calibration"] = {"offsets": "no"}
        with self.assertRaises(ValueError):
            Session().load(bad)

    def test_holdout_streams_are_labelled_and_repeatable(self):
        words = [f"w{i}" for i in range(500)]
        a = jobs.holdout(words, "x", streams=5, length=20, start=0.5)
        self.assertEqual(a, jobs.holdout(words, "x", streams=5, length=20, start=0.5))
        self.assertTrue(all(s["truth"] == "x" and len(s["tokens"]) == 20 for s in a))
        self.assertTrue(all(int(s["tokens"][0][1:]) >= 250 for s in a))
        with self.assertRaises(ValueError):
            jobs.holdout(words[:10], "x", length=20)


class FrozenMeansFrozenTests(unittest.TestCase):
    def test_scores_do_not_depend_on_which_context_the_job_names(self):
        # a stream that repeats one pair reaches the save-point strength; that must not reach the web that scores it
        s = session()
        jobs.import_context(s, context(names=[["door", 9], ["key", 4], ["boot", 3]], web=[["key", "door", 7, -8]]))
        streams = [["key", "boot"] * 8, ["door", "key"] * 8]
        by_a = jobs.run_job(s, job(*streams, context="a"))
        by_b = jobs.run_job(s, job(*streams, context="b"))
        for x, y in zip(by_a["streams"], by_b["streams"]):
            self.assertEqual(x["scores"], y["scores"])
        self.assertEqual(s.contexts["a"]["web"], [["door", "key", 5, 3]])


class ConceptTests(unittest.TestCase):
    def mapped(self):
        """a context whose table holds concepts; houses and keys have aliases, and other catches the rest"""
        s = Session()
        s.load(EXAMPLES["learning link"])
        data = {"format": "aether-context", "version": 2, "name": "m",
                "names": [["~house", 9], ["~key", 4], ["~other", 3]],
                "web": [["~house", "~key", 5, 3], ["~key", "~house", 2, -1]],
                "aliases": {"Door": "~house", "cottage": "~house", "1234": "~key", "latch": "~key"},
                "other": "~other"}
        jobs.import_context(s, data)
        return s, data

    def test_many_tokens_map_to_one_concept(self):
        s, _ = self.mapped()
        reply = jobs.run_job(s, job(["door", "latch", "cottage", "latch"], [1234, "cottage"], context="m"))
        first, second = reply["streams"]
        self.assertEqual([p[:2] for p in first["pairs"]], [["~house", "~key"], ["~key", "~house"]])
        self.assertEqual([p[:2] for p in second["pairs"]], [["~key", "~house"]])     # 1234 is read as text
        self.assertEqual(first["unknown"], [])

    def test_the_catch_all_takes_what_nothing_else_claims(self):
        s, data = self.mapped()
        reply = jobs.run_job(s, job(["door", "zebra", "latch"], context="m"))
        st = reply["streams"][0]
        self.assertEqual((st["unknown"], st["to_other"]), ([], 1))
        self.assertEqual([p[:2] for p in st["pairs"]], [["~house", "~other"], ["~other", "~key"]])
        del data["other"]
        s2 = Session()
        s2.load(EXAMPLES["learning link"])
        jobs.import_context(s2, data)
        st = jobs.run_job(s2, job(["door", "zebra", "latch"], context="m"))["streams"][0]
        self.assertEqual(st["unknown"], [[1, "zebra"]])
        self.assertNotIn("to_other", st)

    def test_related_gives_what_follows_and_precedes(self):
        s, _ = self.mapped()
        reply = jobs.run_job(s, job(["door", "latch"], context="m", related=["cottage", "zebra", "latch"], top=3))
        r = reply["related"]
        self.assertEqual(r["cottage"], {"concept": "~house", "after": [["~key", 5, 3]], "before": [["~key", 2, -1]]})
        self.assertEqual(r["latch"]["after"], [["~house", 2, -1]])
        self.assertEqual(r["zebra"]["concept"], "~other")                            # the catch-all
        with self.assertRaises(ValueError):
            jobs.run_job(s, job(["door"], context="m", top=0))

    def test_the_mapping_is_kept_by_the_file_the_library_and_a_save(self):
        s, data = self.mapped()
        out = jobs.export_context(s, "m")
        self.assertEqual((out["version"], out["other"]), (2, "~other"))
        self.assertEqual(out["aliases"]["door"], "~house")                            # keys are kept lower case
        again = Session()
        again.load(s.save())
        self.assertEqual(again.contexts["m"], s.contexts["m"])
        again.switch_context("m")
        self.assertEqual((again.aliases, again.other), (s.contexts["m"]["aliases"], "~other"))
        self.assertEqual(jobs.export_context(again)["aliases"], out["aliases"])
        reply = jobs.run_job(again, job(["cottage", "latch"], context="m"))
        self.assertEqual(reply["streams"][0]["unknown"], [])

    def test_bad_mappings_are_refused(self):
        s, data = self.mapped()
        for change, reason in [({"aliases": {"x": "~nothing"}}, "must be in the table"),
                               ({"aliases": ["x"]}, "aliases is"),
                               ({"other": "~nothing"}, "catch-all"),
                               ({"version": 1}, "version 2")]:
            with self.assertRaises(ValueError, msg=reason) as e:
                jobs.check_context({**data, **change})
            self.assertIn(reason, str(e.exception))

    def test_a_context_made_from_text_maps_the_whole_vocabulary(self):
        from vm.ingest import context_from, words
        text = words("the cat sat on the mat and the dog sat on the rug " * 30 + "a bird sang on the wire " * 10)
        data = context_from(text, "t", concepts={"own": 3, "clusters": 3, "vocab": 20, "context": 6})
        self.assertEqual(data["version"], 2)
        snap = jobs.check_context(data)
        concepts = {n for n, _ in snap["names"]}
        self.assertLessEqual(len(concepts), 3 + 3 + 1)
        self.assertTrue(set(data["aliases"].values()) <= concepts)
        self.assertTrue(all(c in concepts for c in (data.get("other"),) if c))
