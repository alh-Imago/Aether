"""Which activity is this?  WISDM (51 people, 18 activities, phone accelerometer at 20 Hz) turned into symbols.

    python3 -m examples.activity_wisdm WISDM_RAW_DIR OUT.txt        (raw/phone/accel or raw/watch/accel)

The engine needs symbols, so every window of W readings (W = 20, one second) is described by a few numbers and the windows
of the TRAINING people are grouped by k-means into K shape-symbols (the "learned shape clusters" encoder).  Each activity's
web is the ordered pairs of neighbouring window symbols (a repeat of the same symbol is a pair too, because standing still
IS the same shape again and again), from the training people only.  Test: other people, never seen, pieces of 20 and 60
windows (20 and 60 seconds) cut at random from their recording of each activity.
Encoders:  both   = mean and spread of x, y, z                (orientation and movement)
           shape  = spread and size of change only            (movement only, so holding the phone differently does not matter)
Baseline:  single = the same symbols without their order.
"""
import glob
import os
import random
import sys
from collections import Counter, defaultdict
from math import log2

import numpy as np
import pandas as pd
from sklearn.cluster import MiniBatchKMeans

from sim.grid import STRENGTH_MAX
from vm.scoring import web_score

W = 20
MIN_COUNT = 2


def load(d):
    out = {}                                           # (person, activity) -> windows x features
    for f in sorted(glob.glob(os.path.join(d, "*.txt"))):
        df = pd.read_csv(f, header=None, names=["p", "a", "t", "x", "y", "z"], dtype={"z": str})
        df["z"] = df["z"].str.rstrip(";").astype(float)
        for a, g in df.groupby("a"):
            v = g[["x", "y", "z"]].to_numpy()
            n = len(v) // W
            if n < 10:
                continue
            w = v[:n * W].reshape(n, W, 3)
            mean, sd = w.mean(1), w.std(1)
            jerk = np.abs(np.diff(w, axis=1)).mean(1)
            mag = np.linalg.norm(w, axis=2)
            out[(int(g["p"].iloc[0]), a)] = {"both": np.hstack([mean, sd]),
                                              "shape": np.hstack([sd, jerk, mag.std(1, keepdims=True), np.abs(np.diff(mag, axis=1)).mean(1, keepdims=True)])}
    return out


def web_of(counter):
    return {p: (max(1, min(STRENGTH_MAX, int(log2(n)) + 1)), 0) for p, n in counter.items() if n >= MIN_COUNT}


def run(d, out, K=64):
    data = load(d)
    people = sorted({p for p, _ in data})
    acts = sorted({a for _, a in data})
    test_people = set(people[2::3])
    lines = []

    def say(s=""):
        print(s, flush=True)
        lines.append(s)

    say("people %d (test %d)  activities %d  recordings %d  windows %d" % (len(people), len(test_people), len(acts), len(data), sum(len(v["both"]) for v in data.values())))
    rng = random.Random(7)
    for enc in ("both", "shape"):
        for k in (16, K, 256):
            train = np.vstack([v[enc] for (p, a), v in data.items() if p not in test_people])
            mu, sd = train.mean(0), train.std(0) + 1e-9
            km = MiniBatchKMeans(k, random_state=0, n_init=3, batch_size=4096).fit((train - mu) / sd)
            seq = {key: km.predict((v[enc] - mu) / sd).tolist() for key, v in data.items()}
            for mode in ("pairs", "single"):
                cnt = {a: Counter() for a in acts}
                for (p, a), s in seq.items():
                    if p in test_people:
                        continue
                    cnt[a].update(zip(s, s[1:]) if mode == "pairs" else [(x, x) for x in s])
                webs = {a: web_of(c) for a, c in cnt.items()}
                row = []
                for L in (20, 60):
                    right = n = 0
                    r2 = random.Random(3)
                    for (p, a), s in seq.items():
                        if p not in test_people or len(s) < L + 1:
                            continue
                        for _ in range(20):
                            st = r2.randrange(len(s) - L)
                            piece = s[st:st + L]
                            pr = list(zip(piece, piece[1:])) if mode == "pairs" else [(x, x) for x in piece]
                            sc = {b: web_score(webs[b], pr, k) for b in acts}
                            right += max(sc, key=sc.get) == a
                            n += 1
                    row.append(100 * right / n)
                say("%-5s K=%-3d %-6s  20 windows %5.1f%%   60 windows %5.1f%%   (chance %.1f%%)" % (enc, k, mode, row[0], row[1], 100 / len(acts)))
    open(out, "w").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
