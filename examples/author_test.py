"""Which author wrote this stream?  python3 -m examples.author_test NAME=file[,file] NAME=file ...

Each NAME is a context. With several files the last file of each NAME is the test text and the
others train; with one file the first 70% trains and the last 30% tests. Project Gutenberg
headers and footers are cut. Only counts are printed. Two table choices:
  commonest   the 255 commonest tokens of all the training text (names and topic words get in)
  shared      the 255 commonest tokens that are common (at least 1 per 10,000 words) in EVERY context,
              so names and subject words drop out and what is left is the small words and the
              general vocabulary: style, not subject
Set EQUAL=1 to cut every context to the same amount of training and test text.
Methods as in real_corpus.py.
"""
import os
import random
import re
import sys
from collections import Counter

from examples.real_corpus import METHODS, score
from vm.ingest import web_from


def words(path):
    text = open(path, errors="ignore").read()
    a = text.find("*** START OF")
    b = text.find("*** END OF")
    if a >= 0:
        text = text[text.find("\n", a):b if b > a else len(text)]
    return re.findall(r"[a-z']+", text.replace("gsl_stats July 10, 2008", "").lower())


def load(args):
    data = {}
    for arg in args:
        name, files = arg.split("=", 1)
        files = files.split(",")
        if len(files) > 1:
            parts = [words(f) for f in files]
            data[name] = (sum(parts[:-1], []), parts[-1])
        else:
            w = words(files[0])
            k = int(len(w) * 0.7)
            data[name] = (w[:k], w[k:])
    if os.environ.get("EQUAL"):          # same amount of training and test text for every context
        k = min(len(tr) for tr, _ in data.values())
        t = min(len(te) for _, te in data.values())
        data = {n: (tr[:k], te[:t]) for n, (tr, te) in data.items()}
    return data


def table(data, mode, size=255):
    if mode == "commonest":
        c = Counter(w for tr, _ in data.values() for w in tr)
        keep = [w for w, _ in c.most_common(size)]
    else:
        per = {n: Counter(tr) for n, (tr, _) in data.items()}
        shared = [w for w in set().union(*per.values())
                  if all(per[n][w] * 10000 >= len(data[n][0]) for n in per)]
        total = Counter()
        for c in per.values():
            total.update({w: c[w] for w in shared})
        keep = [w for w, _ in total.most_common(size)]
    return {w: i + 1 for i, w in enumerate(sorted(keep))}


def models(data, names):
    out = {}
    for n, (tr, _) in data.items():
        v = [w for w in tr if w in names]
        web = web_from(v, names, window=1, min_count=2)
        out[n] = {"bag": Counter(v), "n": len(v), "web": web, "unordered": {frozenset(p) for p in web},
                  "pairs": Counter(zip(v, v[1:])), "from": Counter(v[:-1])}
    return out


def trial(data, names, mods, L, rng, n=int(os.environ.get("N", 200))):
    hits, total = Counter(), 0
    for k, (_, te) in data.items():
        v = [w for w in te if w in names]
        for _ in range(n):
            i = rng.randrange(0, max(1, len(v) - L))
            kept = v[i:i + L]
            total += 1
            for how in METHODS:
                hits[how] += max(mods, key=lambda c: score(mods[c], kept, how, len(names))) == k
    return {h: 100 * hits[h] // total for h in METHODS}


def main():
    data = load(sys.argv[1:])
    print("tokens (train / test): " + ", ".join(f"{k} {len(tr)}/{len(te)}" for k, (tr, te) in data.items()))
    for mode in ("commonest", "shared"):
        names = table(data, mode)
        mods = models(data, names)
        print(f"\ntable: {mode}, {len(names)} meanings; {len(data)} contexts (guessing = {100 // len(data)}%)")
        print(f"{'stream words':>13}" + "".join(f"{m:>13}" for m in METHODS))
        for L in (5, 10, 20, 40, 80):
            r = trial(data, names, mods, L, random.Random(L))
            print(f"{L:>13}" + "".join(f"{r[m]:>12}%" for m in METHODS))


if __name__ == "__main__":
    main()
