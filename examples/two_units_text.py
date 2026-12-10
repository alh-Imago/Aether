"""Two units on the ten authors: words (unit A) and sentence rhythm (unit B), and a bridge between them.

    python3 -m examples.two_units_text VECTORS.gz OUT.txt        (needs the same books as examples/many_authors.py)

Unit A = the word web as in many_authors (13-bit table: 500 own words + 6000 clusters, ordered word pairs).
Unit B = sentence rhythm: each sentence is a symbol (length in 8 equal-use bands x how it ends: . ? ! other); the web is the
         ordered pairs of successive sentences. B never sees a word.
Bridge = pairs (word concept, length band of the sentence the word sits in): "this author uses this word in long / short
         sentences". The only place the two units meet.
Each author has the three webs, built from the author's other books (leave-one-book-out as before). A stream is words
[s, s+L) of the held-out book; B and the bridge see the same stretch. Scores are total log-likelihoods, offsets cross-fitted
as in many_authors. Compared: A alone, B alone, A + B added, bridge alone, A + B + bridge.
"""
import glob
import os
import random
import re
import sys
from collections import Counter, defaultdict
from statistics import mean

import numpy as np

from examples.lobo_test import OVERLAP, U
from examples.many_authors import AUTHORS, NEW, NLTK, REG
from examples.scale_tests import pairs_count, web_of
from vm.ingest import concepts_from, concept_of, load_vectors, words
from vm.scoring import web_score, web_total

SPLIT = re.compile(r"(?<=[.!?])[\"')\]]*\s+")
BANDS = 8


def raw_text(src):
    kind, ref = src
    if kind == "old":
        t = open(glob.glob(U + "*" + ref + "*")[0], errors="replace").read()
    elif kind == "new":
        t = open(f"{NEW}Book {ref}.txt", errors="replace").read()
    else:
        t = open(NLTK + ref + ".txt", errors="replace").read()
    a, b = t.find("*** START OF"), t.find("*** END OF")
    if a >= 0:
        t = t[t.index("\n", a):b if b > a else len(t)]
    return t


def parse(t):
    """tokens, sentence number of each token, and per sentence (length, ending class)."""
    toks, sent_of, sents = [], [], []
    for s in SPLIT.split(t):
        w = words(s)
        if not w:
            continue
        s = s.strip()
        end = s[-1] if s else ""
        end = {".": 0, "?": 1, "!": 2}.get(end, 3) if end in ".?!" else 3
        sents.append((len(w), end))
        toks += w
        sent_of += [len(sents) - 1] * len(w)
    return toks, sent_of, sents


def main(vector_file, out):
    lens = [int(x) for x in os.environ.get("LENS", "600,1500").split(",")]
    per = int(os.environ.get("PER", 60))
    parsed = {}
    for n, (a, g, src) in REG.items():
        parsed[n] = parse(raw_text(src))
    tested = [n for n in REG if len(parsed[n][0]) >= 20000]
    allwords = [w for p in parsed.values() for w in p[0]]
    vec = load_vectors(vector_file, set(allwords))
    names, aliases, other = concepts_from(allwords, vectors=vec, limit=65535, own=500, clusters=6000, vocab=40000)
    smooth = 200
    cuts = np.quantile([l for p in parsed.values() for l, _ in p[2]], np.linspace(0, 1, BANDS + 1)[1:-1])
    band = lambda l: int(np.searchsorted(cuts, l))
    mapped, ssym, sband, wband = {}, {}, {}, {}
    for n, (toks, sent_of, sents) in parsed.items():
        mapped[n] = [concept_of(t, names, aliases, other) for t in toks]
        sband[n] = [band(l) for l, _ in sents]
        ssym[n] = [band(l) * 4 + e for l, e in sents]
        wband[n] = [sband[n][i] for i in sent_of]
    A = {n: pairs_count(m) for n, m in mapped.items()}
    B = {n: Counter(zip(s, s[1:])) for n, s in ssym.items()}
    X = {n: Counter(zip(mapped[n], wband[n])) for n in parsed}
    rng = random.Random(11)
    starts = {(n, L): [rng.randrange(len(parsed[n][0]) - L) for _ in range(per)] for n in tested for L in lens}
    q = {}
    for (n, L), ss in starts.items():
        toks, sent_of, _ = parsed[n]
        qa, qb, qx = [], [], []
        for s in ss:
            qa.append(sorted(pairs_count(mapped[n][s:s + L])))
            sl = ssym[n][sent_of[s]:sent_of[s + L - 1] + 1]
            qb.append(list(zip(sl, sl[1:])))
            qx.append(list(zip(mapped[n][s:s + L], wband[n][s:s + L])))
        q[(n, L)] = (qa, qb, qx)
    ok = lambda n, held: n != held and frozenset((n, held)) not in OVERLAP
    f = open(out, "w")

    def say(s=""):
        print(s, flush=True)
        f.write(s + "\n")

    say("ten authors, %d tested books, unit A %d concepts, unit B %d sentence symbols, bridge word x %d length bands" % (len(tested), len(names), BANDS * 4, BANDS))
    combos = ("A words", "B sentence rhythm", "A + B added", "bridge alone", "A + B + bridge", "A + 0.5(B+bridge)", "A + 0.25(B+bridge)")
    raw = {c: {} for c in combos}
    for held in tested:
        wa, wb, wx, ta, tb, tx = {}, {}, {}, {}, {}, {}
        for a in AUTHORS:
            pool = [n for n in parsed if REG[n][0] == a and ok(n, held)]
            ca, cb, cx = Counter(), Counter(), Counter()
            for n in pool:
                ca.update(A[n]); cb.update(B[n]); cx.update(X[n])
            wa[a], wb[a], wx[a] = web_of(ca, 2), web_of(cb, 2), web_of(cx, 2)
            ta[a], tb[a], tx[a] = web_total(wa[a]), web_total(wb[a]), web_total(wx[a])
        for L in lens:
            qa, qb, qx = q[(held, L)]
            rows = {c: [] for c in combos}
            for pa, pb, px in zip(qa, qb, qx):
                sa = {a: web_score(wa[a], pa, smooth, total=ta[a]) for a in AUTHORS}
                sb = {a: web_score(wb[a], pb, BANDS * 4, total=tb[a]) if pb else 0.0 for a in AUTHORS}
                sx = {a: web_score(wx[a], px, smooth, total=tx[a]) for a in AUTHORS}
                rows["A words"].append(sa)
                rows["B sentence rhythm"].append(sb)
                rows["A + B added"].append({a: sa[a] + sb[a] for a in AUTHORS})
                rows["bridge alone"].append(sx)
                rows["A + B + bridge"].append({a: sa[a] + sb[a] + sx[a] for a in AUTHORS})
                rows["A + 0.5(B+bridge)"].append({a: sa[a] + 0.5 * (sb[a] + sx[a]) for a in AUTHORS})
                rows["A + 0.25(B+bridge)"].append({a: sa[a] + 0.25 * (sb[a] + sx[a]) for a in AUTHORS})
            for c in combos:
                raw[c][(held, L)] = rows[c]

    def evaluate(rw, L):
        right = {}
        for held in tested:
            true = REG[held][0]
            per_class = defaultdict(lambda: defaultdict(list))
            for other_b in tested:
                if other_b == held:
                    continue
                for sc in rw[(other_b, L)]:
                    mu = mean(sc.values())
                    for a in AUTHORS:
                        per_class[REG[other_b][0]][a].append(sc[a] - mu)
            off = {a: mean(mean(per_class[k][a]) for k in AUTHORS if per_class[k][a]) for a in AUTHORS}
            right[held] = sum(max(sc, key=lambda a: sc[a] - off[a]) == true for sc in rw[(held, L)]) / len(rw[(held, L)])
        return right

    for L in lens:
        say("\n--- %d-word streams (chance 10%%) ---" % L)
        for c in combos:
            r = evaluate(raw[c], L)
            by = defaultdict(list)
            for n in tested:
                by[REG[n][0]].append(r[n])
            say("   %-20s %5.1f%%   %s" % (c, 100 * mean(mean(v) for v in by.values()), ", ".join("%s %.0f" % (a[:4], 100 * mean(by[a])) for a in AUTHORS)))
    f.close()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
