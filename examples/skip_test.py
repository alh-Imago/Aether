"""Do links that skip words help?   python3 -m examples.skip_test VECTORS.gz [WINDOWS e.g. 1,2,3,4]

Host side, GloVe concept table (as `ingest --vectors`). The web links a concept to each of the next `window` concepts
(window 1 = adjacent pairs, what the cells do today); a stream is scored on the same kind of pairs. Three author
contexts (Kipling, Dickens, Defoe: several books each) tested on held-out books; strangers are the eleven other
Book 14 writers and Aguilar. Offsets and the clear-best margin are calibrated as vm.jobs.calibrate does, with strangers.
"""
import os
import random
import sys
from statistics import mean

from examples.embedding_test import text
from vm.ingest import concepts_from, concept_of, load_vectors, web_from, words
from vm.scoring import web_score

U = "/mnt/user-data/uploads/"
LEN = int(os.environ.get("LEN", 200))
TRAIN = {"Kipling": ["4d7c7455", "19996278", "8b629d7b"], "Dickens": ["6ce273bf", "acc1818e", "15e2b087", "757c66db"],
         "Defoe": ["9cf9d055", "c0b9161e"]}
HELD = {"Kipling": "8efbd340", "Dickens": "a3ab8920", "Defoe": "fa609737"}
STORIES = {"Hogg": (1344, 1943), "Irving": (1944, 2436), "Hawthorne": (2437, 2829), "Poe": (2830, 3544),
           "Brown": (3545, 4056), "Stockton": (4504, 4844), "Twain": (4845, 5240), "Harte": (5241, 5669),
           "Hardy": (5670, 6635), "James": (6636, 8010), "Stevenson": (8011, 8831)}


def streams_from(tokens, n, length, lo, hi, seed):
    rng = random.Random(seed)
    a, b = int(len(tokens) * lo), int(len(tokens) * hi)
    return [tokens[s:s + length] for s in (rng.randrange(a, b - length) for _ in range(n))]


def pairs_of(mapped, window):
    return sorted({(mapped[i], mapped[j]) for i in range(len(mapped)) for j in range(i + 1, min(len(mapped), i + 1 + window))
                   if mapped[i] != mapped[j]})


def auc(a, b):
    return sum((x > y) + 0.5 * (x == y) for x in a for y in b) / (len(a) * len(b))


def margin_for(rows, target=0.9, min_called=5):
    rows = sorted(rows, key=lambda r: -r[0])
    found, right = None, 0
    for i, (lead, ok) in enumerate(rows):
        right += ok
        if not (i + 1 < len(rows) and rows[i + 1][0] == lead) and i + 1 >= min_called and right / (i + 1) >= target:
            found = lead
    return found


def main(vectors_file, windows):
    train = {a: [w for p in ps for w in text(p)] for a, ps in TRAIN.items()}
    held = {a: text(p) for a, p in HELD.items()}
    lines = open(next(iter(__import__("glob").glob(U + "15304a71*")))).read().split("\n")
    stories = {w: words(" ".join(lines[a - 1:b])) for w, (a, b) in STORIES.items()}
    stories["Aguilar"] = text("6598e24c") + text("86233d93")
    vocab = set().union(*map(set, train.values()))
    vec = load_vectors(vectors_file, vocab)
    names, aliases, other = concepts_from([w for t in train.values() for w in t], vectors=vec)
    f = lambda t: concept_of(t, names, aliases, other)
    mapped_train = {a: [f(t) for t in ts] for a, ts in train.items()}
    cal_known = [(a, s) for a, t in held.items() for s in streams_from(t, 60, LEN, 0, 0.5, 1)]
    test_known = [(a, s) for a, t in held.items() for s in streams_from(t, 100, LEN, 0.5, 1, 2)]
    cal_str = [("none", s) for w, t in stories.items() if w != "Aguilar" for s in streams_from(t, 15, LEN, 0, 0.5, 3)]
    test_str = [("none", s) for w, t in stories.items() if w != "Aguilar" for s in streams_from(t, 30, LEN, 0.5, 1, 4)]
    test_str += [("none", s) for s in streams_from(stories["Aguilar"], 200, LEN, 0, 1, 5)]
    print(f"{len(test_known)} known test streams, {len(test_str)} stranger test streams, {LEN} words each")
    for w in windows:
        webs = {a: web_from(m, names, w, 2) for a, m in mapped_train.items()}
        sc = lambda toks: {a: web_score({k: list(v) for k, v in wb.items()}, pairs_of([f(t) for t in toks], w), len(names))
                           for a, wb in webs.items()}
        def score_all(rows):
            return [(t, sc(s)) for t, s in rows]
        ck, cs, tk, ts = score_all(cal_known), score_all(cal_str), score_all(test_known), score_all(test_str)
        offsets = {c: mean(mean(s[c] - mean(s.values()) for t, s in ck if t == k) for k in TRAIN) for c in TRAIN}
        def lead(s, top=False):
            v = sorted((x - offsets[c], c) for c, x in s.items())[::-1]
            return (v[0][0] - v[1][0], v[0][1])
        cal_rows = [(lead(s)[0], lead(s)[1] == t) for t, s in ck + cs]
        margin = margin_for(cal_rows)
        right = sum(lead(s)[1] == t for t, s in tk)
        per = {a: sum(lead(s)[1] == t for t, s in tk if t == a) for a in TRAIN}
        called = [(lead(s)[0] >= margin, lead(s)[1] == t) for t, s in tk] if margin is not None else []
        n_called = sum(c for c, _ in called); n_right = sum(c and ok for c, ok in called)
        claimed = sum(margin is not None and lead(s)[0] >= margin for t, s in ts)
        a = auc([lead(s)[0] for t, s in tk], [lead(s)[0] for t, s in ts])
        web_size = mean(len(wb) for wb in webs.values())
        print(f"window {w}: top score right {right} of {len(tk)} ({right / len(tk):.0%}); lead separates known from strangers "
              f"{a:.2f}; clear best called {n_called} (right {n_right}); strangers claimed {claimed} of {len(ts)}; "
              f"web pairs per context {web_size:.0f}; per author right of 100: {per}")


if __name__ == "__main__":
    main(sys.argv[1], [int(x) for x in (sys.argv[2] if len(sys.argv) > 2 else "1,2,3,4").split(",")])
