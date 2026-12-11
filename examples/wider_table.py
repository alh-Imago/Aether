"""A wider table for unit 2: a second table that recognises the KIND of writing, joined to the author finding.  Then a reset rule.

    python3 -m examples.wider_table VECTORS.gz OUT.txt

Units that give a finding and a confidence band for every 600-word passage (leave-one-book-out as before):
    A  author:  ten word-pair webs (13-bit table)
    G  kind:    five word-pair webs, one per kind of writing: novel, stories, essays (with speeches), travel, history (with memoir).
                Plays and poetry (one book each) are left out of this experiment.
Unit 2 learns, per true author, a web over the findings: ordered pairs of successive A findings; with G in it, also successive G findings
and the CROSS pairs (A finding, G finding) of the same passage - the associations between the two tables.
Part 1  does unit G recognise the kind?   Part 2  the map of associations (what kind each author's passages are taken for)
Part 3  steady source, windows of K passages: unit 1 sum, unit 2 (A), unit 2 (A+G)
Part 4  one passage corrected from its neighbours (K = 5), as before
Part 5  the source switches (12 passages of author X, then 12 of Y): decay reader, unit 2 (A), unit 2 (A+G), each with and without a RESET:
        when two successive confident findings (top margin band) name the same new author, the old context is dropped and the reader starts
        again from those two passages ("a different style has arrived").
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
from examples.two_units_text import parse, raw_text
from vm.ingest import concepts_from, concept_of, load_vectors
from vm.scoring import web_score, web_total

P = 600
RUN = 12
STREAMS = int(os.environ.get("STREAMS", 300))
SMOOTHV = 200
KIND = {"novel": "novel", "stories": "stories", "essays": "essays", "speeches": "essays", "travel": "travel", "history": "history", "memoir": "history"}
KINDS = ("novel", "stories", "essays", "travel", "history")


def main(vector_file, out):
    parsed = {n: parse(raw_text(src)) for n, (a, g, src) in REG.items() if g in KIND}
    tested = [n for n in parsed if len(parsed[n][0]) >= 20000]
    allwords = [w for p in parsed.values() for w in p[0]]
    vec = load_vectors(vector_file, set(allwords))
    names, aliases, other = concepts_from(allwords, vectors=vec, limit=65535, own=500, clusters=6000, vocab=40000)
    mapped = {n: [concept_of(t, names, aliases, other) for t in p[0]] for n, p in parsed.items()}
    W = {n: pairs_count(m) for n, m in mapped.items()}
    ok = lambda n, held: n != held and frozenset((n, held)) not in OVERLAP
    kind = lambda n: KIND[REG[n][1]]
    auth = lambda n: REG[n][0]
    f = open(out, "w")

    def say(s=""):
        print(s, flush=True)
        f.write(s + "\n")

    rec = {n: [] for n in tested}
    for held in tested:
        wa, ta, wg, tg = {}, {}, {}, {}
        for a in AUTHORS:
            c = Counter()
            for n in parsed:
                if auth(n) == a and ok(n, held):
                    c.update(W[n])
            wa[a] = web_of(c, 2); ta[a] = web_total(wa[a])
        for k in KINDS:
            c = Counter()
            for n in parsed:
                if kind(n) == k and ok(n, held):
                    c.update(W[n])
            wg[k] = web_of(c, 2); tg[k] = web_total(wg[k])
        for i in range(min(60, len(mapped[held]) // P)):
            pr = sorted(pairs_count(mapped[held][i * P:(i + 1) * P]))
            rec[held].append({"A": {a: web_score(wa[a], pr, SMOOTHV, total=ta[a]) for a in AUTHORS},
                              "G": {k: web_score(wg[k], pr, SMOOTHV, total=tg[k]) for k in KINDS}})
    say("%d books (plays and poetry left out), %d passages of %d words" % (len(tested), sum(len(v) for v in rec.values()), P))
    for key, classes, truth in (("A", AUTHORS, auth), ("G", KINDS, kind)):
        for held in tested:
            pc = defaultdict(lambda: defaultdict(list))
            for ob in tested:
                if ob == held:
                    continue
                for r in rec[ob]:
                    mu = mean(r[key].values())
                    for c in classes:
                        pc[truth(ob)][c].append(r[key][c] - mu)
            off = {c: mean(mean(pc[k][c]) for k in classes if pc[k][c]) for c in classes}
            for r in rec[held]:
                r["adj" + key] = {c: r[key][c] - off[c] for c in classes}
        ms = []
        for n in tested:
            for r in rec[n]:
                v = sorted(r["adj" + key].values(), reverse=True)
                r["m" + key] = v[0] - v[1]
                ms.append(r["m" + key])
        ms.sort()
        cut = (ms[len(ms) // 3], ms[2 * len(ms) // 3])
        for n in tested:
            for r in rec[n]:
                best = max(classes, key=lambda c: r["adj" + key][c])
                r["f" + key] = best
                band = 0 if r["m" + key] <= cut[0] else (1 if r["m" + key] <= cut[1] else 2)
                r["b" + key] = band
                r["s" + key] = classes.index(best) * 3 + band
    allr = [r for n in tested for r in rec[n]]
    say("\nPart 1: single passages: author right %.1f%%, kind right %.1f%% (chance 10%% / 20%%)" % (
        100 * mean(r["fA"] == auth(n) for n in tested for r in rec[n]), 100 * mean(r["fG"] == kind(n) for n in tested for r in rec[n])))
    byk = defaultdict(list)
    for n in tested:
        byk[kind(n)].append(mean(r["fG"] == kind(n) for r in rec[n]))
    say("   kind right by kind (books): " + ", ".join("%s %.0f%% (%d)" % (k, 100 * mean(v), len(v)) for k, v in byk.items()))

    say("\nPart 2: what kind each author's passages are taken for (%% of the author's passages)")
    say("   %-11s %s" % ("", "  ".join("%-8s" % k for k in KINDS)))
    for a in AUTHORS:
        c = Counter(r["fG"] for n in tested if auth(n) == a for r in rec[n])
        t = sum(c.values())
        say("   %-11s %s" % (a, "  ".join("%-8s" % ("%.0f%%" % (100 * c[k] / t)) for k in KINDS)))

    def pA(seq):
        return [(x, x) for x in seq] + list(zip(seq, seq[1:]))

    def pAG(rs):
        a = [r["sA"] for r in rs]
        g = [30 + r["sG"] for r in rs]
        return [(x, x) for x in a + g] + list(zip(a, a[1:])) + list(zip(g, g[1:])) + list(zip(a, g))

    cA = {n: Counter(pA([r["sA"] for r in rec[n]])) for n in tested}
    cAG = {n: Counter(pAG(rec[n])) for n in tested}

    def webs_excluding(*held):
        wa = {a: Counter() for a in AUTHORS}
        wag = {a: Counter() for a in AUTHORS}
        for n in tested:
            if all(ok(n, h) for h in held):
                wa[auth(n)].update(cA[n]); wag[auth(n)].update(cAG[n])
        return {a: web_of(c, 2) for a, c in wa.items()}, {a: web_of(c, 2) for a, c in wag.items()}

    w2 = {n: webs_excluding(n) for n in tested}
    say("\nPart 3: steady source, windows of K successive passages: share right")
    say("   K    unit 1 (middle)   sum of scores   unit 2 (A)   unit 2 (A+G)")
    for K in (3, 5, 9):
        res = defaultdict(list)
        for n in tested:
            r = rec[n]
            for i in range(0, len(r) - K + 1, K):
                w = r[i:i + K]
                res["one"].append(w[K // 2]["fA"] == auth(n))
                tot = {a: sum(x["adjA"][a] for x in w) for a in AUTHORS}
                res["sum"].append(max(tot, key=tot.get) == auth(n))
                s = {a: web_score(w2[n][0][a], pA([x["sA"] for x in w]), 30) for a in AUTHORS}
                res["u2"].append(max(s, key=s.get) == auth(n))
                s = {a: web_score(w2[n][1][a], pAG(w), 45) for a in AUTHORS}
                res["u2g"].append(max(s, key=s.get) == auth(n))
        say("   %-3d  %5.1f%%            %5.1f%%          %5.1f%%        %5.1f%%    (%d windows)" % (K, *(100 * mean(res[k]) for k in ("one", "sum", "u2", "u2g")), len(res["one"])))

    say("\nPart 4: each passage judged from the 5 passages around it (unit 1 wrong on the share shown)")
    cnt = {m: [0, 0] for m in ("u2", "u2g")}
    wrong = tot_n = 0
    for n in tested:
        r = rec[n]
        for i in range(2, len(r) - 2):
            w = r[i - 2:i + 3]
            tot_n += 1
            was = r[i]["fA"] == auth(n)
            wrong += not was
            for m, web, fn, ns in (("u2", w2[n][0], lambda x: pA([y["sA"] for y in x]), 30), ("u2g", w2[n][1], pAG, 45)):
                s = {a: web_score(web[a], fn(w), ns) for a in AUTHORS}
                got = max(s, key=s.get) == auth(n)
                cnt[m][0] += (not was) and got
                cnt[m][1] += was and not got
    for m, label in (("u2", "unit 2 (A)"), ("u2g", "unit 2 (A+G)")):
        say("   %-13s of %d passages unit 1 is wrong on %d; fixes %d, breaks %d (net %+d, %.1f%% right after)" % (
            label, tot_n, wrong, cnt[m][0], cnt[m][1], cnt[m][0] - cnt[m][1], 100 * (tot_n - wrong + cnt[m][0] - cnt[m][1]) / tot_n))

    # Part 5: switching
    rng = random.Random(21)
    methods = ("decay 0.6", "decay 0.6 + reset", "unit 2 (A)", "unit 2 (A) + reset", "unit 2 (A+G)", "unit 2 (A+G) + reset")
    hit = {m: defaultdict(list) for m in methods}
    pre = {m: [] for m in methods}
    settle = {m: [] for m in methods}
    resets = {m: [0, 0] for m in methods}      # resets fired inside the first run (wrong), after the switch (right)
    done = 0
    while done < STREAMS:
        x, y = rng.sample(tested, 2)
        if auth(x) == auth(y) or len(rec[x]) < 2 * RUN or len(rec[y]) < 2 * RUN:
            continue
        sx = rng.randrange(len(rec[x]) - RUN + 1)
        sy = rng.randrange(len(rec[y]) - RUN + 1)
        stream = rec[x][sx:sx + RUN] + rec[y][sy:sy + RUN]
        truth = [auth(x)] * RUN + [auth(y)] * RUN
        wa2, wag2 = webs_excluding(x, y)
        wins = {m: [] for m in methods}
        state = {m: {a: 0.0 for a in AUTHORS} for m in ("decay 0.6", "decay 0.6 + reset")}
        start = {m: 0 for m in methods}
        lead = {m: None for m in methods}
        for t in range(2 * RUN):
            cur = stream[t]
            picks = {}
            for m in methods:
                reset_ok = m.endswith("+ reset")
                if reset_ok and t >= 1 and lead[m] is not None:
                    p1 = stream[t - 1]
                    if cur["bA"] == 2 and p1["bA"] == 2 and cur["fA"] == p1["fA"] and cur["fA"] != lead[m] and start[m] < t - 1:
                        start[m] = t - 1
                        resets[m][t >= RUN] += 1
                        if m in state:
                            state[m] = {a: 0.0 for a in AUTHORS}
                            for r in (p1, cur):
                                for a in AUTHORS:
                                    state[m][a] = 0.6 * state[m][a] + r["adjA"][a]
                            picks[m] = max(AUTHORS, key=state[m].get)
                            lead[m] = picks[m]
                            continue
                if m.startswith("decay"):
                    for a in AUTHORS:
                        state[m][a] = 0.6 * state[m][a] + cur["adjA"][a]
                    picks[m] = max(AUTHORS, key=state[m].get)
                else:
                    w = stream[max(start[m], t - 4):t + 1]
                    if "A+G" in m:
                        s = {a: web_score(wag2[a], pAG(w), 45) for a in AUTHORS}
                    else:
                        s = {a: web_score(wa2[a], pA([r["sA"] for r in w]), 30) for a in AUTHORS}
                    picks[m] = max(s, key=s.get)
                lead[m] = picks[m]
            for m in methods:
                wins[m].append(picks[m] == truth[t])
        for m in methods:
            pre[m] += wins[m][4:RUN]
            for lag in range(RUN):
                hit[m][min(lag, 5)].append(wins[m][RUN + lag])
            k = next((i for i in range(RUN, 2 * RUN - 1) if wins[m][i] and wins[m][i + 1]), 2 * RUN)
            settle[m].append(k - RUN)
        done += 1
    say("\nPart 5: %d streams, the source changes after 12 passages; share right at each position" % STREAMS)
    say("   %-21s %-8s %6s %6s %6s %6s %6s %7s   %-9s %s" % ("reader", "before", "lag 0", "lag 1", "lag 2", "lag 3", "lag 4", "lag 5+", "settle", "resets: wrong (before) / right (after)"))
    for m in methods:
        say("   %-21s %6.1f%%  %5.1f%% %5.1f%% %5.1f%% %5.1f%% %5.1f%% %6.1f%%   %-9.1f %s" % (
            m, 100 * mean(pre[m]), *(100 * mean(hit[m][k]) for k in range(6)), mean(settle[m]),
            ("%d / %d" % tuple(resets[m])) if m.endswith("reset") else ""))
    f.close()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
