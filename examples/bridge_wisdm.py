"""Does a second unit, joined to the first by a bridge web, see something the two units do not see apart?

    python3 -m examples.bridge_wisdm OUT.txt

Unit A = phone accelerometer, unit B = phone gyroscope, recorded together (WISDM, same clock; the start is trimmed so both
begin at the same instant).  Each has its own encoder (windows of 20 readings, movement-only features, 64 shape-symbols,
fitted on the training people).  Per activity three webs are built from the training people:
    A web      ordered pairs of neighbouring A symbols
    B web      ordered pairs of neighbouring B symbols
    bridge     pairs (A symbol, B symbol) of the SAME window, or B of the NEXT window (lag 1); no order inside a unit
Compared on 60-window pieces of unseen people: A alone, B alone, A + B added, the bridge alone, and A + B + bridge.
Scores are per pair, so each part counts the same.
"""
import glob
import os
import random
import sys
from collections import Counter

import numpy as np
import pandas as pd

from vm.encode import WindowEncoder, _pairs, _web
from vm.scoring import web_score

ROOT = "/tmp/har/wisdm-dataset/wisdm-dataset/raw/phone/"


def read(path):
    df = pd.read_csv(path, header=None, names=["p", "a", "t", "x", "y", "z"], dtype={"z": str})
    df["z"] = df["z"].str.rstrip(";").astype(float)
    return df


def recordings():
    out = {}
    for f in sorted(glob.glob(ROOT + "accel/*.txt")):
        g = ROOT + "gyro/" + os.path.basename(f).replace("accel", "gyro")
        if not os.path.exists(g):
            continue
        a, b = read(f), read(g)
        for act, ga in a.groupby("a"):
            gb = b[b["a"] == act]
            if len(ga) < 400 or len(gb) < 400:
                continue
            t0 = max(ga["t"].iloc[0], gb["t"].iloc[0])
            va = ga[ga["t"] >= t0][["x", "y", "z"]].to_numpy()
            vb = gb[gb["t"] >= t0][["x", "y", "z"]].to_numpy()
            n = min(len(va), len(vb))
            out[(int(ga["p"].iloc[0]), act)] = (va[:n], vb[:n])
    return out


def run(out):
    rec = recordings()
    people = sorted({p for p, _ in rec})
    test_p = set(people[2::3])
    acts = sorted({a for _, a in rec})
    train = {k: v for k, v in rec.items() if k[0] not in test_p}
    test = {k: v for k, v in rec.items() if k[0] in test_p}
    lines = []

    def say(s=""):
        print(s, flush=True)
        lines.append(s)

    say("recordings with both sensors: %d (train %d, test %d), %d activities" % (len(rec), len(train), len(test), len(acts)))
    encA = WindowEncoder(20, "shape", 64).fit([v[0] for v in train.values()])
    encB = WindowEncoder(20, "shape", 64).fit([v[1] for v in train.values()])
    seq = {k: (encA.encode(v[0]), encB.encode(v[1])) for k, v in rec.items()}
    for lag in (0, 1):
        cA = {a: Counter() for a in acts}
        cB = {a: Counter() for a in acts}
        cX = {a: Counter() for a in acts}
        for (p, a), (sa, sb) in seq.items():
            if p in test_p:
                continue
            n = min(len(sa), len(sb))
            cA[a].update(_pairs(sa[:n], True))
            cB[a].update(_pairs(sb[:n], True))
            cX[a].update(zip(sa[:n - lag], sb[lag:n]))
        wA = {a: _web(c) for a, c in cA.items()}
        wB = {a: _web(c) for a, c in cB.items()}
        wX = {a: _web(c) for a, c in cX.items()}
        rng = random.Random(3)
        L = 60
        names = ("A alone", "B alone", "A + B added", "bridge alone", "A + B + bridge")
        right = {k: 0 for k in names}
        n = 0
        for (p, a), (sa, sb) in seq.items():
            if p not in test_p:
                continue
            m = min(len(sa), len(sb))
            if m <= L + 1:
                continue
            for _ in range(20):
                st = rng.randrange(m - L - 1)
                pa, pb = sa[st:st + L], sb[st:st + L]
                prA, prB = _pairs(pa, True), _pairs(pb, True)
                prX = list(zip(pa[:L - lag], pb[lag:L]))
                s = {}
                for c in acts:
                    sA = web_score(wA[c], prA, 64) / len(prA)
                    sB = web_score(wB[c], prB, 64) / len(prB)
                    sX = web_score(wX[c], prX, 64) / len(prX)
                    s[c] = (sA, sB, sA + sB, sX, sA + sB + sX)
                for i, nm in enumerate(names):
                    right[nm] += max(acts, key=lambda c: s[c][i]) == a
                n += 1
        say("\nbridge pairs: A at window t with B at window t%s   (%d pieces of %d windows, chance %.1f%%)" % ("" if lag == 0 else "+1", n, L, 100 / len(acts)))
        for nm in names:
            say("   %-15s %5.1f%%" % (nm, 100 * right[nm] / n))
    open(out, "w").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    run(sys.argv[1])
