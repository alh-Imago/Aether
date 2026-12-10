"""The same three data sets through the generic front end (vm/encode.py): the encoder settings are chosen by the data.

    python3 -m examples.generic_run WHICH OUT.txt      WHICH = malware | keyrecs | cmu | wisdm

For each data set the training part is split once more (validation), every setting in a small grid is tried, the best one
on validation is refitted on the whole training part and used once on the test part.  Hand-picked numbers from the earlier
runs are printed beside it.
"""
import glob
import json
import os
import random
import sys
from collections import defaultdict

import numpy as np
import pandas as pd

from vm.encode import BandEncoder, SymbolEncoder, WindowEncoder, evaluate, tune

LINES = []


def say(s=""):
    print(s, flush=True)
    LINES.append(s)


def show_table(table):
    for acc, st in table[:6]:
        say("      %5.1f%%  validation  %s" % (100 * acc, st))


def malware():
    d = "/tmp/mal2"
    z = np.load(os.path.join(d, "malapi_sequences.npz"))
    ids, off, lab = z["ids"], z["offsets"], z["labels"]
    names = {i: n for i, n in enumerate(sorted(json.load(open(os.path.join(d, "summary.json")))["malapi"]["class_counts"]))}
    item = lambda i: (names[int(lab[i])], ids[off[i]:off[i + 1]].tolist())
    sp = json.load(open(os.path.join(d, "splits.json")))["classifier"]
    rng = random.Random(4)
    tr = list(sp["train"])
    rng.shuffle(tr)
    cut = len(tr) // 5
    val, fit = [item(i) for i in tr[:cut]], [item(i) for i in tr[cut:]]
    train, test = [item(i) for i in sp["train"]], [item(i) for i in sp["test"]]
    say("malware families: train %d, validation %d, test %d" % (len(fit), len(val), len(test)))
    best, table = tune(SymbolEncoder, {"top": [30, 100, 314]}, fit, val, cap=200)
    show_table(table)
    say("   chosen %s" % best)
    for piece, ref in ((None, "whole sample: hand-picked 43.8%"), (100, "100 calls: hand-picked 37.4%")):
        acc, _ = evaluate(lambda: SymbolEncoder(**best), train, test, piece=piece, draws=1, cap=200)
        say("   test, %s -> generic %.1f%%" % (ref, 100 * acc))


def typing(path, tag, split):
    import csv
    rows = list(csv.reader(open(path)))
    head, rows = rows[0], rows[1:]
    if tag == "cmu":
        cols = [i for i, h in enumerate(head) if h.startswith("H.") or h.startswith("DD.")]
    else:
        cols = [i for i, h in enumerate(head) if h.startswith("DD.") or (h.startswith("DU.") and h.split(".")[1] == h.split(".")[2])]
    ses = [split(r) for r in rows]
    data = [(r[0], [float(r[i]) for i in cols], s) for r, s in zip(rows, ses)]
    train = [(p, v) for p, v, s in data if s == 1]
    test = [(p, v) for p, v, s in data if s == 2]
    byp = defaultdict(list)                      # validation: each person's later retypes (first half fit, second half validate)
    for x in train:
        byp[x[0]].append(x)
    fit = [x for v in byp.values() for x in v[:len(v) // 2]]
    val = [x for v in byp.values() for x in v[len(v) // 2:]]
    say("%s: train %d retypes, test %d, %d measurements per retype" % (tag, len(train), len(test), len(cols)))
    best, table = tune(BandEncoder, {"bands": [4, 8, 16]}, fit, val)
    show_table(table)
    say("   chosen %s" % best)
    acc, out = evaluate(lambda: BandEncoder(**best), train, test)
    say("   test, 1 retype -> generic %.1f%%" % (100 * acc))
    by = defaultdict(list)
    for l, sc in out:
        by[l].append(sc)
    rng = random.Random(1)
    for m in (5,):
        right = n = 0
        for l, lst in by.items():
            for _ in range(40):
                pick = rng.sample(lst, m)
                tot = {k: sum(s[k] for s in pick) for k in pick[0]}
                right += max(tot, key=tot.get) == l
                n += 1
        say("   test, %d retypes -> generic %.1f%%" % (m, 100 * right / n))


def wisdm():
    d = "/tmp/har/wisdm-dataset/wisdm-dataset/raw/phone/accel"
    items = []
    for f in sorted(glob.glob(os.path.join(d, "*.txt"))):
        df = pd.read_csv(f, header=None, names=["p", "a", "t", "x", "y", "z"], dtype={"z": str})
        df["z"] = df["z"].str.rstrip(";").astype(float)
        for a, g in df.groupby("a"):
            if len(g) >= 400:
                items.append((int(g["p"].iloc[0]), a, g[["x", "y", "z"]].to_numpy()))
    people = sorted({p for p, _, _ in items})
    test_p = set(people[2::3])
    rest = [p for p in people if p not in test_p]
    val_p = set(rest[1::4])
    train = [(a, v) for p, a, v in items if p not in test_p]
    test = [(a, v) for p, a, v in items if p in test_p]
    fit = [(a, v) for p, a, v in items if p not in test_p and p not in val_p]
    val = [(a, v) for p, a, v in items if p in val_p]
    say("wisdm: %d people, train %d recordings (validation %d people), test %d recordings" % (len(people), len(train), len(val_p), len(test)))
    best, table = tune(WindowEncoder, {"w": [10, 20, 40], "feats": ["both", "shape"], "k": [64, 256]}, fit, val, piece=20, draws=10, keep_repeats=True)
    show_table(table)
    say("   chosen %s" % best)
    for piece, ref in ((20, "20 windows: hand-picked 36.1%"), (60, "60 windows: hand-picked 39.8%")):
        acc, _ = evaluate(lambda: WindowEncoder(**best), train, test, piece=piece, draws=20, keep_repeats=True)
        say("   test, %s -> generic %.1f%%" % (ref, 100 * acc))


def _line(name, r):
    return "   %-7s known called %5.1f%%, of those right %5.1f%%, strangers claimed %5.1f%%   (known vs stranger ROC area %.3f)" % (
        name, 100 * r["known_called"], 100 * r["called_right"], 100 * r["strangers_claimed"], r["auc"])


def strangers_run(which):
    from vm.encode import strangers
    if which == "malware":
        d = "/tmp/mal2"
        z = np.load(os.path.join(d, "malapi_sequences.npz"))
        ids, off, lab = z["ids"], z["offsets"], z["labels"]
        names = {i: n for i, n in enumerate(sorted(json.load(open(os.path.join(d, "summary.json")))["malapi"]["class_counts"]))}
        item = lambda i: (names[int(lab[i])], ids[off[i]:off[i + 1]].tolist())
        sp = json.load(open(os.path.join(d, "splits.json")))["classifier"]
        train, test = [item(i) for i in sp["train"]], [item(i) for i in sp["test"]]
        say("malware: each family in turn is the stranger (8 rounds), calibration on another family")
        for nm, r in strangers(lambda: SymbolEncoder(top=314), train, test, 8, cap=200).items():
            say(_line(nm, r))
    elif which == "wisdm":
        d = "/tmp/har/wisdm-dataset/wisdm-dataset/raw/phone/accel"
        items = []
        for f in sorted(glob.glob(os.path.join(d, "*.txt"))):
            df = pd.read_csv(f, header=None, names=["p", "a", "t", "x", "y", "z"], dtype={"z": str})
            df["z"] = df["z"].str.rstrip(";").astype(float)
            for a, g in df.groupby("a"):
                if len(g) >= 400:
                    items.append((int(g["p"].iloc[0]), a, g[["x", "y", "z"]].to_numpy()))
        people = sorted({p for p, _, _ in items})
        test_p = set(people[2::3])
        train = [(a, v) for p, a, v in items if p not in test_p]
        test = [(a, v) for p, a, v in items if p in test_p]
        say("wisdm: 18 activities dealt into 6 groups of 3 strangers; unseen people; 60 windows of 20 readings, movement-only, 64 clusters")
        for nm, r in strangers(lambda: WindowEncoder(w=20, feats="shape", k=64), train, test, 6, piece=60, draws=20, keep_repeats=True).items():
            say(_line(nm, r))
    else:
        import csv
        path, tag, split = ("/tmp/keyrecs/fixed-text.csv", "keyrecs", lambda r: 1 if r[1] == "1" else 2) if which == "keyrecs" else (
            "/tmp/5832ad43-archive4/DSL-StrongPasswordData.csv", "cmu", lambda r: 1 if int(r[1]) <= 4 else 2)
        rows = list(csv.reader(open(path)))
        head, rows = rows[0], rows[1:]
        if tag == "cmu":
            cols = [i for i, h in enumerate(head) if h.startswith("H.") or h.startswith("DD.")]
            bands = 8
        else:
            cols = [i for i, h in enumerate(head) if h.startswith("DD.") or (h.startswith("DU.") and h.split(".")[1] == h.split(".")[2])]
            bands = 8
        data = [(r[0], [float(r[i]) for i in cols], split(r)) for r in rows]
        train = [(p, v) for p, v, s in data if s == 1]
        test = [(p, v) for p, v, s in data if s == 2]
        say("%s: people dealt into 5 groups (about %d strangers each), 5 retypes added together, %d bands" % (tag, len({p for p, _ in train}) // 5, bands))
        for nm, r in strangers(lambda: BandEncoder(bands), train, test, 5, group=5).items():
            say(_line(nm, r))


def main():
    which = sys.argv[1]
    if len(sys.argv) > 3 and sys.argv[3] == "strangers":
        strangers_run(which)
    elif which == "malware":
        malware()
    elif which == "keyrecs":
        typing("/tmp/keyrecs/fixed-text.csv", "keyrecs", lambda r: 1 if r[1] == "1" else 2)
        say("   hand-picked: 1 retype 45.4%, 5 retypes 68.5%")
    elif which == "cmu":
        typing("/tmp/5832ad43-archive4/DSL-StrongPasswordData.csv", "cmu", lambda r: 1 if int(r[1]) <= 4 else 2)
        say("   hand-picked: 1 retype 74.9%, 5 retypes 90.0%")
    elif which == "wisdm":
        wisdm()
    open(sys.argv[2], "w").write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
