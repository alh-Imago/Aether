"""The same question on real text.  python3 -m examples.real_corpus BOOK.txt [page_offset]

BOOK.txt is `pdftotext -layout` of Ben Klemens, "Modeling with Data" (the file Alan attached; it is not
kept in this repository and nothing from it is printed here, only counts). Each chapter is one
context: C, databases, matrices and models, graphics, distributions, linear projections, hypothesis
testing, maximum likelihood, Monte Carlo. The first 70% of each chapter's pages train (names from the
commonest tokens, web from vm/ingest.py); the last 30% are cut into streams of L words; each method
says which chapter a stream came from. A table holds at most 255 meanings, so words outside it are
skipped, as they would be on the card. Methods as in context_task.py, plus "bag NB" (naive Bayes on
word counts, the usual strong baseline for topics).
"""
import random
import re
import sys
from collections import Counter
from math import log

from vm.ingest import names_from, web_from
from vm.scoring import web_score

CHAPTERS = {"C": (17, 73), "databases": (74, 112), "matrices": (113, 156), "graphics": (157, 188),
            "distributions": (219, 263), "linear": (264, 294), "hypothesis": (295, 324),
            "likelihood": (325, 354), "monte carlo": (355, 380)}
STOP = set("the a an of to and in is it that this for are as be with on by or at from we if not can".split())


def tokens(text):
    return re.findall(r"[a-z_][a-z_0-9]*", text.lower())


def load(path, offset):
    pages = open(path, errors="ignore").read().split("\f")
    data = {}
    for name, (a, b) in CHAPTERS.items():
        body = []
        for i in range(a + offset - 1, b + offset):
            body += tokens(pages[i].replace("gsl_stats July 10, 2008", ""))
        data[name] = body
    return data


def models_for(data, size, drop_stop):
    train = {k: v[: int(len(v) * 0.7)] for k, v in data.items()}
    allw = [w for v in train.values() for w in v if not (drop_stop and w in STOP)]
    names = names_from(allw, size)
    out = {}
    for k, v in train.items():
        v = [w for w in v if w in names]
        web = web_from(v, names, window=1, min_count=2)
        out[k] = {"bag": Counter(v), "n": len(v), "web": web, "unordered": {frozenset(p) for p in web},
                  "pairs": Counter(zip(v, v[1:])), "from": Counter(v[:-1])}
    return names, out


def score(m, kept, how, V):
    pairs = list(zip(kept, kept[1:]))
    if how == "bag NB":
        return sum(log((m["bag"][w] + 0.5) / (m["n"] + 0.5 * V)) for w in kept)
    if how == "bag overlap":
        s = set(kept)
        voc = set(m["bag"])
        return len(s & voc) / max(1, len(s | voc))
    if how == "unordered":
        k = {frozenset(p) for p in pairs}
        return len(k & m["unordered"]) / max(1, len(k | m["unordered"]))
    if how == "ordered":
        k = set(pairs)
        return len(k & set(m["web"])) / max(1, len(k | set(m["web"])))
    if how == "weighted":
        return sum(m["web"][p][0] + (m["web"][p][1] > 0) for p in pairs if p in m["web"])
    if how == "web NB":
        return web_score(m["web"], pairs, V)
    return sum(log((m["pairs"][p] + 0.1) / (m["from"][p[0]] + 0.1 * V)) for p in pairs)


METHODS = ("bag NB", "bag overlap", "unordered", "ordered", "weighted", "web NB", "bigram NB")


def run(data, names, models, L, rng, n=60, shuffled=False):
    tests = {k: v[int(len(v) * 0.7):] for k, v in data.items()}
    hits = Counter()
    total = 0
    for k, v in tests.items():
        v = [w for w in v if w in names]
        for _ in range(n):
            i = rng.randrange(0, max(1, len(v) - L))
            kept = v[i:i + L]
            if shuffled:
                kept = rng.sample(kept, len(kept))
            total += 1
            for how in METHODS:
                best = max(models, key=lambda c: score(models[c], kept, how, len(names)))
                hits[how] += best == k
            hits["weighted, shuffled"] += 0
    return {h: 100 * hits[h] // total for h in METHODS}


def main():
    path = sys.argv[1]
    offset = int(sys.argv[2]) if len(sys.argv) > 2 else 17
    data = load(path, offset)
    print("tokens per context: " + ", ".join(f"{k} {len(v)}" for k, v in data.items()))
    for size, drop in ((255, False), (255, True), (64, True)):
        names, models = models_for(data, size, drop)
        print(f"\ntable of {size} meanings{', common function words left out' if drop else ''}; "
              f"{len(CHAPTERS)} contexts (guessing = {100 // len(CHAPTERS)}%)")
        print(f"{'stream words':>13}" + "".join(f"{m:>13}" for m in METHODS))
        for L in (5, 10, 20, 40, 80):
            r = run(data, names, models, L, random.Random(L))
            print(f"{L:>13}" + "".join(f"{r[m]:>12}%" for m in METHODS))


if __name__ == "__main__":
    main()
