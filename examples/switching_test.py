"""The source changes part-way.  Can the units let go of the old one, and does a second source help?

    python3 -m examples.switching_test VECTORS.gz OUT.txt

Streams: 12 successive 600-word passages of one held-out book (author X) followed by 12 of another (author Y), 300 random
pairs of books by different authors.  A reader sees the passages one at a time and must say, after each, who is writing NOW
(only the passages so far, never later ones).  Everything is out-of-sample (leave-one-book-out as before; the unit-2 webs
leave out BOTH books of the stream).

Sources (units that each give a finding with a confidence for every passage):
    A  word web (13-bit table, ordered word pairs)            B  sentence-rhythm web (length band x ending, ordered sentence pairs)
Readers compared:
    unit 1        A's finding for this passage alone
    vote 5        majority of the last 5 findings of A
    sum 5         sum of A's adjusted scores over the last 5 passages
    decay 0.6     s = 0.6 * s + A's adjusted scores (old evidence fades, as links fade)
    unit 2 (A)    web over A's findings (finding, margin band): ordered pairs of successive symbols, last 5 passages
    unit 2 (A+B)  the same web with B's findings in it as well: pairs inside A, inside B, and ACROSS A and B at the same passage
                  (the association), last 5 passages
Reported: share right before the switch, and after it at 0, 1, 2, 3, 4, 5-11 passages in, and the average number of passages until the
reader is right twice in a row.
"""
import os
import random
import sys
from collections import Counter, defaultdict
from statistics import mean

import numpy as np

from examples.lobo_test import OVERLAP
from examples.many_authors import AUTHORS, REG
from examples.scale_tests import pairs_count, web_of
from examples.two_units_text import BANDS, parse, raw_text
from vm.ingest import concepts_from, concept_of, load_vectors
from vm.scoring import web_score, web_total

P = 600
RUN = 12
STREAMS = int(os.environ.get("STREAMS", 300))
SMOOTHV = 200


def main(vector_file, out):
    parsed = {n: parse(raw_text(src)) for n, (a, g, src) in REG.items()}
    tested = [n for n in REG if len(parsed[n][0]) >= 20000]
    allwords = [w for p in parsed.values() for w in p[0]]
    vec = load_vectors(vector_file, set(allwords))
    names, aliases, other = concepts_from(allwords, vectors=vec, limit=65535, own=500, clusters=6000, vocab=40000)
    cuts = np.quantile([l for p in parsed.values() for l, _ in p[2]], np.linspace(0, 1, BANDS + 1)[1:-1])
    mapped, ssym = {}, {}
    for n, (toks, sent_of, sents) in parsed.items():
        mapped[n] = [concept_of(t, names, aliases, other) for t in toks]
        ssym[n] = [int(np.searchsorted(cuts, l)) * 4 + e for l, e in sents]
    A = {n: pairs_count(m) for n, m in mapped.items()}
    B = {n: Counter(zip(s, s[1:])) for n, s in ssym.items()}
    ok = lambda n, held: n != held and frozenset((n, held)) not in OVERLAP
    f = open(out, "w")

    def say(s=""):
        print(s, flush=True)
        f.write(s + "\n")

    rec = {n: [] for n in tested}
    for held in tested:
        wa, wb, ta, tb = {}, {}, {}, {}
        for a in AUTHORS:
            ca, cb = Counter(), Counter()
            for n in parsed:
                if REG[n][0] == a and ok(n, held):
                    ca.update(A[n]); cb.update(B[n])
            wa[a], wb[a] = web_of(ca, 2), web_of(cb, 2)
            ta[a], tb[a] = web_total(wa[a]), web_total(wb[a])
        sent_of = parsed[held][1]
        for i in range(min(60, len(mapped[held]) // P)):
            a0, b0 = i * P, (i + 1) * P
            pa = sorted(pairs_count(mapped[held][a0:b0]))
            sl = ssym[held][sent_of[a0]:sent_of[b0 - 1] + 1]
            pb = list(zip(sl, sl[1:]))
            rec[held].append({"A": {a: web_score(wa[a], pa, SMOOTHV, total=ta[a]) for a in AUTHORS},
                              "B": {a: web_score(wb[a], pb, BANDS * 4, total=tb[a]) if pb else 0.0 for a in AUTHORS}})
    say("%d books, %d passages of %d words" % (len(tested), sum(len(v) for v in rec.values()), P))
    for key in ("A", "B"):
        for held in tested:
            pc = defaultdict(lambda: defaultdict(list))
            for ob in tested:
                if ob == held:
                    continue
                for r in rec[ob]:
                    mu = mean(r[key].values())
                    for a in AUTHORS:
                        pc[REG[ob][0]][a].append(r[key][a] - mu)
            off = {a: mean(mean(pc[k][a]) for k in AUTHORS if pc[k][a]) for a in AUTHORS}
            for r in rec[held]:
                r["adj" + key] = {a: r[key][a] - off[a] for a in AUTHORS}
    for key in ("A", "B"):
        ms = []
        for n in tested:
            for r in rec[n]:
                v = sorted(r["adj" + key].values(), reverse=True)
                r["m" + key] = v[0] - v[1]
                ms.append(r["m" + key])
        ms.sort()
        c = (ms[len(ms) // 3], ms[2 * len(ms) // 3])
        for n in tested:
            for r in rec[n]:
                best = max(AUTHORS, key=lambda a: r["adj" + key][a])
                r["f" + key] = best
                r["s" + key] = AUTHORS.index(best) * 3 + (0 if r["m" + key] <= c[0] else (1 if r["m" + key] <= c[1] else 2))
    ra = mean(r["fA"] == REG[n][0] for n in tested for r in rec[n])
    rb = mean(r["fB"] == REG[n][0] for n in tested for r in rec[n])
    say("single passages: unit A alone %.1f%% right, unit B alone %.1f%%" % (100 * ra, 100 * rb))
    NS = 30

    def toksA(r):
        return r["sA"]

    def p2A(seq):
        return [(x, x) for x in seq] + list(zip(seq, seq[1:]))

    def p2AB(rs):
        a = [r["sA"] for r in rs]
        b = [30 + r["sB"] for r in rs]
        return [(x, x) for x in a + b] + list(zip(a, a[1:])) + list(zip(b, b[1:])) + list(zip(a, b))

    cA = {n: Counter(p2A([r["sA"] for r in rec[n]])) for n in tested}
    cAB = {n: Counter(p2AB(rec[n])) for n in tested}
    rng = random.Random(21)
    methods = ("unit 1", "vote 5", "sum 5", "decay 0.6", "unit 2 (A)", "unit 2 (A+B)")
    hit = {m: defaultdict(list) for m in methods}      # lag -> list of right
    pre = {m: [] for m in methods}
    settle = {m: [] for m in methods}
    done = 0
    while done < STREAMS:
        x, y = rng.sample(tested, 2)
        if REG[x][0] == REG[y][0] or len(rec[x]) < 2 * RUN or len(rec[y]) < 2 * RUN:
            continue
        sx = rng.randrange(len(rec[x]) - RUN + 1)
        sy = rng.randrange(len(rec[y]) - RUN + 1)
        stream = rec[x][sx:sx + RUN] + rec[y][sy:sy + RUN]
        truth = [REG[x][0]] * RUN + [REG[y][0]] * RUN
        wa2, wab2 = {a: Counter() for a in AUTHORS}, {a: Counter() for a in AUTHORS}
        for n in tested:
            if ok(n, x) and ok(n, y):
                wa2[REG[n][0]].update(cA[n]); wab2[REG[n][0]].update(cAB[n])
        wa2 = {a: web_of(c, 2) for a, c in wa2.items()}
        wab2 = {a: web_of(c, 2) for a, c in wab2.items()}
        state = {a: 0.0 for a in AUTHORS}
        wins = {m: [] for m in methods}
        for t in range(2 * RUN):
            w = stream[max(0, t - 4):t + 1]
            for a in AUTHORS:
                state[a] = 0.6 * state[a] + stream[t]["adjA"][a]
            pick = {
                "unit 1": stream[t]["fA"],
                "vote 5": Counter(r["fA"] for r in w).most_common(1)[0][0],
                "sum 5": max(AUTHORS, key=lambda a: sum(r["adjA"][a] for r in w)),
                "decay 0.6": max(AUTHORS, key=state.get),
            }
            s = {a: web_score(wa2[a], p2A([r["sA"] for r in w]), NS) for a in AUTHORS}
            pick["unit 2 (A)"] = max(s, key=s.get)
            s = {a: web_score(wab2[a], p2AB(w), 2 * NS) for a in AUTHORS}
            pick["unit 2 (A+B)"] = max(s, key=s.get)
            for m in methods:
                wins[m].append(pick[m] == truth[t])
        for m in methods:
            pre[m] += wins[m][4:RUN]
            for lag in range(RUN):
                hit[m][min(lag, 5)].append(wins[m][RUN + lag])
            k = next((i for i in range(RUN, 2 * RUN - 1) if wins[m][i] and wins[m][i + 1]), 2 * RUN)
            settle[m].append(k - RUN)
        done += 1
    say("\n%d streams (12 passages of one author, then 12 of another); share right at each position" % STREAMS)
    say("   %-14s %-12s %6s %6s %6s %6s %6s %7s   %s" % ("reader", "before", "lag 0", "lag 1", "lag 2", "lag 3", "lag 4", "lag 5+", "passages until right twice"))
    for m in methods:
        say("   %-14s %7.1f%%     %5.1f%% %5.1f%% %5.1f%% %5.1f%% %5.1f%% %6.1f%%   %.1f" % (
            m, 100 * mean(pre[m]), *(100 * mean(hit[m][k]) for k in range(6)), mean(settle[m])))
    f.close()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
