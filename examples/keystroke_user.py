"""Which person typed this?  KeyRecs fixed-text (99 people, one password retyped ~100 times in each of two sessions).

    python3 -m examples.keystroke_user fixed-text.csv OUT.txt

Every retype becomes a stream of symbols: for each key its hold time and for each key-to-next-key gap the down-to-down
time, each cut into B bands (the cut points are the quantiles of the TRAINING session, so bands are equally used) and
named by (which measurement, which band).  The ordered pairs of neighbouring symbols are the person's web, built from
session 1 only, scored as the text test does (vm/scoring.py).  Session 2 is the test: a stream is m retypes added
together (m = 1, 3, 5, 10).  Compared with the same pairs built from the measurements' bands alone (no neighbour:
"single" = pairs of the same measurement in successive retypes are NOT used; the single-symbol table is the baseline).
"""
import csv
import random
import sys
from collections import Counter, defaultdict
from math import log, log2

import numpy as np

from sim.grid import STRENGTH_MAX
from vm.scoring import web_score


def load(path):
    rows = list(csv.reader(open(path)))
    head, rows = rows[0], rows[1:]
    if head[3].startswith("H."):               # CMU benchmark (DSL-StrongPasswordData): hold H.x, down-down DD.x.y, sessions 1-8
        cols = [i for i, h in enumerate(head) if h.startswith("H.") or h.startswith("DD.")]
        ses = ["1" if int(r[1]) <= 4 else "2" for r in rows]      # train on sessions 1-4, test on 5-8
    else:                                       # KeyRecs fixed text: two sessions
        cols = [i for i, h in enumerate(head) if (h.startswith("DD.")) or (h.startswith("DU.") and h.split(".")[1] == h.split(".")[2])]
        ses = [r[1] for r in rows]
    who = [r[0] for r in rows]
    X = np.array([[float(r[i]) for i in cols] for r in rows])
    return head, cols, who, ses, X


def bands(X, train_mask, B):
    cuts = [np.quantile(X[train_mask, j], np.linspace(0, 1, B + 1)[1:-1]) for j in range(X.shape[1])]
    return np.stack([np.searchsorted(cuts[j], X[:, j]) for j in range(X.shape[1])], axis=1)


def web_of(counter, min_count):
    return {p: (max(1, min(STRENGTH_MAX, int(log2(n)) + 1)), 0) for p, n in counter.items() if n >= min_count}


def run(path, out, B=8, min_count=2):
    head, cols, who, ses, X = load(path)
    people = sorted(set(who))
    tr = np.array([s == "1" for s in ses])
    Y = bands(X, tr, B)
    nsym = Y.shape[1] * B
    sym = Y + np.arange(Y.shape[1]) * B                      # symbol = (measurement, band)
    lines = []

    def say(s=""):
        print(s, flush=True)
        lines.append(s)

    say("people %d  measurements per retype %d  bands %d  symbols %d  retypes train %d test %d" % (len(people), Y.shape[1], B, nsym, tr.sum(), (~tr).sum()))
    for mode in ("pairs", "single"):
        cnt = {p: Counter() for p in people}
        for i in np.where(tr)[0]:
            s = sym[i].tolist()
            cnt[who[i]].update(zip(s, s[1:]) if mode == "pairs" else [(a, a) for a in s])
        webs = {p: web_of(c, min_count) for p, c in cnt.items()}
        one = {}                                             # score of every test retype against every person
        for i in np.where(~tr)[0]:
            s = sym[i].tolist()
            pr = list(zip(s, s[1:])) if mode == "pairs" else [(a, a) for a in s]
            one[i] = np.array([web_score(webs[p], pr, nsym) for p in people])
        by = defaultdict(list)
        for i in one:
            by[who[i]].append(i)
        rng = random.Random(1)
        say("\n%s:" % ("neighbour pairs" if mode == "pairs" else "single symbols (no order)"))
        for m in (1, 3, 5, 10):
            right = n = 0
            for p in people:
                idx = by[p]
                for _ in range(40):
                    pick = rng.sample(idx, min(m, len(idx)))
                    sc = sum(one[i] for i in pick)
                    right += people[int(np.argmax(sc))] == p
                    n += 1
            say("   %2d retypes: %5.1f%% of %d streams right (chance %.1f%%)" % (m, 100 * right / n, n, 100 / len(people)))
    open(out, "w").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
