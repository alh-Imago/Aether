import contextlib
import io
import json
import os
import shlex
import tempfile
import unittest

from vm import cli
from vm.session import Session


def run(*lines, session=None):
    """Run command lines on one Session; return (session, everything printed)."""
    session = session or Session()
    seen = []
    for line in lines:
        for part in cli._split(shlex.split(line)):
            cli.run_command(session, part, seen.append)
    return session, "\n".join(seen)


class CliTests(unittest.TestCase):
    def test_one_line_of_commands_runs_in_order(self):
        s, out = run('example "running total" + send W2=4,5 + run + show outputs')
        self.assertEqual([v for _, v in s.outputs["E2"]], [4, 9])
        self.assertIn("E2: #4 #9", out)

    def test_it_does_what_the_page_does(self):
        # the same setup and traffic through act() directly and through the command line
        from vm.commands import act
        page = Session()
        act(page, "/example", {"name": "learning link"})
        act(page, "/context", {"table": "door = 9\nkey = 4"})
        act(page, "/send", {"inputs": {"N1": ["door", "key"], "W1": ["key", "door"]}})
        act(page, "/run", {})
        s, _ = run('example "learning link" + table --text "door = 9, key = 4" + send N1=door,key W1=key,door + run')
        self.assertEqual(s.save(), page.save())

    def test_a_rule_is_made_from_words(self):
        s, _ = run("new 2 1 + rule 0 0 --port NW --op add --out E")
        rules = s.rule_list()
        self.assertEqual((rules[0]["port"], rules[0]["op"], rules[0]["out"]), ("NW", "add", ["E"]))
        s, _ = run("new 2 1 + rule 0 0 --port N --out opposite + delete 0 0 --port N")
        self.assertEqual(s.rule_list(), [])

    def test_bad_commands_say_why(self):
        for line, reason in [("bogus", "invalid choice"), ("send W2", "EDGE=value"), ("send W9=1", "no edge"),
                             ("example nope", "no example"), ("table", "--text"), ("show nonsense", "no section"),
                             ("rule 0 0", "required")]:
            with self.assertRaises(ValueError, msg=line) as e:
                run(line)
            self.assertIn(reason, str(e.exception))

    def test_context_files_and_a_job_by_command(self):
        with tempfile.TemporaryDirectory() as d:
            text = os.path.join(d, "t.txt")
            with open(text, "w") as f:
                f.write("the door key and the door key and the door lock. " * 6)
            ctx, job, reply = (os.path.join(d, n) for n in ("c.json", "j.json", "r.json"))
            s, out = run('example "learning link"', f"ingest {text} --name tiny --out {ctx} --size 20 --store")
            self.assertIn("names", out)
            self.assertIn("tiny", s.contexts)
            with open(job, "w") as f:
                json.dump({"format": "aether-job", "version": 1, "id": "j", "context": "tiny",
                           "streams": [{"id": "a", "tokens": ["door", "key", "and", "door"]}]}, f)
            _, out = run(f"job {job} --out {reply}", session=s)
            self.assertIn("1 stream(s), 1 finished clean", out)
            with open(reply) as f:
                self.assertEqual(json.load(f)["format"], "aether-reply")
            other = Session()
            run(f"importcontext {ctx} --name copy", session=other)
            self.assertEqual(other.contexts["copy"], s.contexts["tiny"])
            _, out = run("match + show library", session=other)
            self.assertIn("copy", out)

    def test_the_session_file_carries_a_setup_between_runs(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "s.json")
            self.assertEqual(cli.main(["--session", f, "example", "learning link", "+", "table", "--text", "door = 9"]), 0)
            self.assertEqual(cli.main(["--session", f, "--no-save", "table", "--text", "x = 1"]), 0)
            with open(f) as fh:
                saved = json.load(fh)
            self.assertEqual(saved["context"]["names"], [["door", 9]])
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(cli.main(["--session", f, "--no-save", "send", "W9=1"]), 1)
            self.assertIn("no edge", err.getvalue())

    def test_call_reaches_any_command(self):
        s, out = run('example "running total" + call /exportcontext \'{}\'')
        self.assertIn("aether-context", out)

    def test_serve_shares_the_session(self):
        import threading
        import urllib.request
        from vm.server import make_server
        s, _ = run('example "running total"')
        server = make_server(0, s)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{server.server_address[1]}"
            run("send W2=3", session=s)
            req = urllib.request.Request(url + "/run", b"{}", {"Content-Type": "application/json"})
            with urllib.request.urlopen(req) as r:
                state = json.load(r)["state"]
            self.assertEqual([v for _, v in state["outputs"]["E2"]], [3])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()


class ConceptCliTests(unittest.TestCase):
    def test_ingest_with_concepts_then_related_and_a_job(self):
        with tempfile.TemporaryDirectory() as d:
            text = os.path.join(d, "t.txt")
            with open(text, "w") as f:
                f.write(("the cat sat on the mat and the dog sat on the rug . " * 30 +
                         "a bird sang on the wire . ") * 3)
            reply = os.path.join(d, "r.json")
            job = os.path.join(d, "j.json")
            with open(job, "w") as f:
                json.dump({"format": "aether-job", "version": 1, "id": "j", "context": "tiny", "related": ["cat"],
                           "streams": [{"id": "a", "tokens": ["the", "cat", "sat", "on", "zebra"]}]}, f)
            s, out = run('example "learning link"', f"ingest {text} --name tiny --concepts --own 4 --clusters 3 --vocab 12 --store",
                         f"related cat zebra --context tiny --top 2", f"job {job} --out {reply}")
            self.assertIn("cat = ", out)
            self.assertIn("after:", out)
            self.assertIn("1 stream(s)", out)
            data = json.load(open(reply))
            self.assertEqual(data["streams"][0]["unknown"], [])             # the catch-all took "zebra"
            self.assertIn("cat", data["related"])
            self.assertEqual(s.contexts["tiny"]["other"], "~other")
