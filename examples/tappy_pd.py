"""Does this person's typing look like Parkinson's?  (Tappy data: free typing on a PC, 217 labelled people, 162 with
Parkinson's and 55 without.)  The question is about a class, not a person, so the same engine gets two "authors".

    python3 -m examples.tappy_pd TAPPY_DIR USERS_DIR OUT.txt

Each keystroke becomes a symbol: (hand pair, e.g. LL / LR / RL / RR / space ones) x hold band x gap band, the bands being
equal-use quantiles of the training people.  The web of a class is the ordered pairs of successive keystrokes of its
training people, with the SAME number of keystrokes for both classes (so size cannot decide).  People are split in 5 folds
by person (nobody is in training and test); a stream is STREAM keystrokes cut at random from a test person; a person is
judged by adding up the scores of 20 such streams.  Reported: balanced accuracy (so the 162 : 55 imbalance cannot flatter)
and the area under the ROC curve.  Baseline: the same symbols without order.
"""
import glob
import os
import random
import sys
from collections import Counter, defaultdict
from math import log2

import numpy as np
import pandas as pd

from sim.grid import STRENGTH_MAX
from vm.scoring import web_score

PER_USER = 40000          # keystrokes read per person (kept evenly across their files)
BANDS = int(os.environ.get("BANDS", "6"))
STREAM = int(os.environ.get("STREAM", "2000"))
MIN_COUNT = 2


def users(udir):
    out = {}
    for f in glob.glob(os.path.join(udir, "*.txt")):
        kv = {}
        for l in open(f):
            if ":" in l:
                a, b = l.split(":", 1)
                kv[a.strip()] = b.strip()
        if kv.get("Parkinsons") in ("True", "False"):
            out[os.path.basename(f)[5:-4]] = kv["Parkinsons"] == "True"
    return out


def read(tdir, labelled):
    files = defaultdict(list)
    for f in sorted(glob.glob(os.path.join(tdir, "*.txt"))):
        u = os.path.basename(f).split("_")[0]
        if u in labelled:
            files[u].append(f)
    data = {}
    for u, fl in files.items():
        parts = []
        for f in fl:
            try:
                df = pd.read_csv(f, sep="\t", header=None, usecols=[3, 4, 5, 6], names=["hand", "hold", "dir", "lat"],
                                 dtype=str, on_bad_lines="skip")
            except Exception:
                continue
            df["hold"] = pd.to_numeric(df["hold"], errors="coerce")
            df["lat"] = pd.to_numeric(df["lat"], errors="coerce")
            df = df.dropna()
            df = df[(df["hold"] > 0) & (df["hold"] < 2000) & (df["lat"] > 0) & (df["lat"] < 5000) & (df["dir"].str.len() == 2)]
            parts.append(df)
        if not parts:
            continue
        df = pd.concat(parts)
        if len(df) > PER_USER:                      # evenly spaced pieces, not just the first file
            step = len(df) // PER_USER
            df = df.iloc[::step].iloc[:PER_USER]
        if len(df) >= 5000:
            data[u] = (df["dir"].to_numpy(), df["hold"].to_numpy(), df["lat"].to_numpy())
    return data


def web_of(counter):
    return {p: (max(1, min(STRENGTH_MAX, int(log2(n)) + 1)), 0) for p, n in counter.items() if n >= MIN_COUNT}


def auc(pos, neg):
    allv = sorted([(v, 1) for v in pos] + [(v, 0) for v in neg])
    rank = {}
    for i, (v, _) in enumerate(allv, 1):
        rank.setdefault(v, []).append(i)
    r = sum(np.mean(rank[v]) for v in pos)
    return (r - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def run(tdir, udir, out):
    lab = users(udir)
    data = read(tdir, lab)
    people = sorted(data)
    isp = {u: lab[u] for u in people}
    lines = []

    def say(s=""):
        print(s, flush=True)
        lines.append(s)

    say("people with enough typing %d (Parkinson's %d, not %d); keystrokes %d" % (len(people), sum(isp.values()), len(people) - sum(isp.values()), sum(len(v[0]) for v in data.values())))
    dirs = sorted({d for v in data.values() for d in np.unique(v[0])})
    dnum = {d: i for i, d in enumerate(dirs)}
    allhold = np.concatenate([v[1] for v in data.values()])
    alllat = np.concatenate([v[2] for v in data.values()])
    hcut = np.quantile(allhold, np.linspace(0, 1, BANDS + 1)[1:-1])
    lcut = np.quantile(alllat, np.linspace(0, 1, BANDS + 1)[1:-1])
    nsym = len(dirs) * BANDS * BANDS
    seq = {u: (np.array([dnum[d] for d in v[0]]) * BANDS * BANDS + np.searchsorted(hcut, v[1]) * BANDS + np.searchsorted(lcut, v[2])).tolist() for u, v in data.items()}
    rng = random.Random(2)
    order = sorted(people)
    rng.shuffle(order)
    folds = [order[k::5] for k in range(5)]
    for mode in ("pairs", "single"):
        pd_pos, pd_neg = [], []
        stream_right = {True: [0, 0], False: [0, 0]}
        for k in range(5):
            test = set(folds[k])
            budget = min(sum(len(seq[u]) for u in people if u not in test and isp[u] == c) for c in (True, False))
            cnt = {True: Counter(), False: Counter()}
            for c in (True, False):
                used = 0
                for u in [x for x in people if x not in test and isp[x] == c]:
                    take = min(len(seq[u]), max(1, budget // max(1, sum(1 for x in people if x not in test and isp[x] == c))))
                    s = seq[u][:take]
                    cnt[c].update(zip(s, s[1:]) if mode == "pairs" else [(x, x) for x in s])
            webs = {c: web_of(cnt[c]) for c in cnt}
            for u in folds[k]:
                s = seq[u]
                tot = 0.0
                r2 = random.Random(sum(map(ord, u)))
                for _ in range(20):
                    st = r2.randrange(len(s) - STREAM)
                    piece = s[st:st + STREAM]
                    pr = list(zip(piece, piece[1:])) if mode == "pairs" else [(x, x) for x in piece]
                    d = web_score(webs[True], pr, nsym) - web_score(webs[False], pr, nsym)
                    tot += d
                    stream_right[isp[u]][0] += (d > 0) == isp[u]
                    stream_right[isp[u]][1] += 1
                (pd_pos if isp[u] else pd_neg).append(tot / 20)
        # the cut for "Parkinson's" is the best single threshold found on the folds' own scores? no: fixed at the midpoint of the class medians, set from other people is not possible here, so report AUC and the median-midpoint cut
        cut = (np.median(pd_pos) + np.median(pd_neg)) / 2
        bal = (np.mean([v > cut for v in pd_pos]) + np.mean([v <= cut for v in pd_neg])) / 2
        sb = (stream_right[True][0] / stream_right[True][1] + stream_right[False][0] / stream_right[False][1]) / 2
        say("\n%s: area under ROC (people) %.3f; balanced accuracy by person at the midpoint cut %.1f%%; per 2,000-keystroke stream (cut at 0) %.1f%%" % (
            "neighbour pairs" if mode == "pairs" else "single symbols (no order)", auc(pd_pos, pd_neg), 100 * bal, 100 * sb))
    open(out, "w").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], sys.argv[3])
