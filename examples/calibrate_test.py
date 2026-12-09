"""Does calibrating the matcher make "clear best" mean something?   python3 -m examples.calibrate_test AUTHOR=train.txt,test.txt ...

Contexts are one per author: a web from the train text. Streams of 60 words come from the test text, half
from its first half (calibration set) and half from its second (test set). Every stream goes through
vm.jobs.run_job, so the cells do the pairing. Then:
  raw        the top score wins, "clear best" when it leads by the fixed 2.0
  offset     each context's mean score on the calibration streams is taken off (a web that scores high on
             everything stops winning by size alone)
  thresholds the smallest lead that gave 90% right on the calibration streams is used on the test streams
Prints accuracy, and for each way of calling "clear" how many streams it called and how many of those were right.
"""
import os
import random
import sys
from statistics import mean

from vm import jobs
from vm.examples import EXAMPLES
from vm.ingest import names_from, web_from, words
from vm.session import Session

LEN, PER, TARGET = int(os.environ.get("LEN", 60)), int(os.environ.get("PER", 100)), 0.9


def load(paths):
    return words(" ".join(open(p, encoding="utf-8", errors="replace").read() for p in paths))


def main(args):
    authors = {}
    for a in args:
        name, _, files = a.partition("=")
        train, test = files.split(",")
        authors[name] = (load([train]), load([test]))
    names = names_from([w for t, _ in authors.values() for w in t], 200)
    s = Session()
    s.load(EXAMPLES["learning link"])
    for name, (train, _) in authors.items():
        web = web_from(train, names, 1, 2)
        jobs.import_context(s, {"format": "aether-context", "version": 1, "name": name,
                                "names": [[n, v] for n, v in sorted(names.items(), key=lambda kv: kv[1])],
                                "web": [[a, b, st, ln] for (a, b), (st, ln) in sorted(web.items())]})
    rng = random.Random(7)
    sets = {"calibration": [], "test": []}
    for name, (_, test) in authors.items():
        half = len(test) // 2
        for which, lo, hi in (("calibration", 0, half), ("test", half, len(test))):
            for i in range(PER):
                a = rng.randrange(lo, hi - LEN)
                sets[which].append((name, test[a:a + LEN]))
    scores = {}
    for which, items in sets.items():
        job = {"format": "aether-job", "version": 1, "id": which, "context": next(iter(authors)),
               "streams": [{"id": str(i), "tokens": t} for i, (_, t) in enumerate(items)]}
        reply = jobs.run_job(s, job)
        scores[which] = [({n: sc for n, sc in r["scores"]}, truth) for r, (truth, _) in zip(reply["streams"], items)]
    offset = {n: mean(sc[n] - mean(sc.values()) for sc, _ in scores["calibration"]) for n in authors}

    def call(sc, off):
        ranked = sorted(((v - off.get(n, 0), n) for n, v in sc.items()), reverse=True)
        return ranked[0][1], ranked[0][0] - ranked[1][0]

    zero = {}
    rows = {}
    for label, off in (("raw", zero), ("offset", offset)):
        rows[label] = {w: [call(sc, off) + (t,) for sc, t in scores[w]] for w in scores}
    for label in rows:
        calib = sorted(rows[label]["calibration"], key=lambda r: -r[1])
        best_t = None
        for i in range(len(calib)):          # the smallest lead where those at or above it were >= TARGET right
            top = calib[:i + 1]
            if sum(r[0] == r[2] for r in top) / len(top) >= TARGET:
                best_t = calib[i][1]
        test = rows[label]["test"]
        acc = mean(r[0] == r[2] for r in test)
        print(f"{label:7} accuracy on test {acc:.0%}  ({LEN} words a stream)")
        order = sorted(test, key=lambda r: r[1])
        n = len(order) // 4
        print("        right by lead, weakest quarter to strongest: " +
              "  ".join(f"{mean(r[0] == r[2] for r in order[i * n:(i + 1) * n]):.0%}" for i in range(4)))
        for how, t in (("fixed lead 2.0", 2.0), (f"calibrated lead {best_t if best_t is None else round(best_t, 2)}", best_t)):
            if t is None:
                print(f"        {how}: no lead reached {TARGET:.0%} on the calibration streams")
                continue
            called = [r for r in test if r[1] >= t]
            right = sum(r[0] == r[2] for r in called)
            print(f"        {how}: called {len(called)} of {len(test)}, right {right}"
                  f"{f' ({right / len(called):.0%})' if called else ''}")


if __name__ == "__main__":
    main(sys.argv[1:])
