"""Unit 1 gives a finding with a profile for every passage; unit 2 learns from sequences of findings.

    python3 -m examples.stacked_text VECTORS.gz OUT.txt

Unit 1: the ten-author word web (13-bit table, leave-one-book-out as in many_authors). Every held-out book is cut into
successive, non-overlapping passages of P words (default 600, at most 60 per book). For each passage unit 1 gives a PROFILE:
    finding     the best author (after the cross-fitted offsets)
    margin      best minus second best (adjusted score)
    coverage    share of the passage's distinct pairs that the best author's web has seen
    focus       share of the best-over-runner-up advantage that comes from the strongest 10% of the pairs
Part 1: does the profile predict unit 1's errors?  (accuracy by third of each)
Unit 2: its alphabet is unit 1's findings: symbol = (finding, margin band 1..3).  Its web per true author is the ordered pairs of
successive symbols (plus each symbol with itself), built from the findings of OTHER books.  Findings of every book are out-of-sample
(each book's findings come from webs that never saw it), but a training book's findings come from webs that did see the held-out
book: a small leak, noted, not corrected.
Part 2: for windows of K passages (K = 3, 5, 9) compare: unit 1 alone on the window's middle passage, a majority vote of the
window's findings, the sum of unit 1's scores over the window, and unit 2 on the window's symbols.
Part 3: does unit 2 correct unit 1's wrong passages from their neighbours?
"""
import glob
import os
import pickle
import sys
from collections import Counter, defaultdict
from math import log
from statistics import mean

from examples.lobo_test import OVERLAP, U, body
from examples.many_authors import AUTHORS, REG, read_text
from examples.scale_tests import pairs_count, web_of
from vm.ingest import concepts_from, concept_of, load_vectors
from vm.scoring import SMOOTH, web_score, web_total

P = int(os.environ.get("PASSAGE", 600))
MAXP = int(os.environ.get("MAXPASSAGES", 60))
SMOOTHV = 200


def pair_scores(web, pairs, total):
    room = total + SMOOTH * SMOOTHV * SMOOTHV
    return [log(((2 ** (web[p][0] - 1)) if p in web else 0) / room + SMOOTH / room) for p in pairs]


def main(vector_file, out):
    text = {n: body(glob.glob(U + "*" + src[1] + "*")[0]) if src[0] == "old" else read_text(src) for n, (a, g, src) in REG.items()}
    tested = [n for n in REG if len(text[n]) >= 20000]
    allwords = [w for t in text.values() for w in t]
    vec = load_vectors(vector_file, set(allwords))
    names, aliases, other = concepts_from(allwords, vectors=vec, limit=65535, own=500, clusters=6000, vocab=40000)
    mapped = {n: [concept_of(t, names, aliases, other) for t in ts] for n, ts in text.items()}
    whole = {n: pairs_count(m) for n, m in mapped.items()}
    ok = lambda n, held: n != held and frozenset((n, held)) not in OVERLAP
    f = open(out, "w")

    def say(s=""):
        print(s, flush=True)
        f.write(s + "\n")

    passages = {n: [(i * P, (i + 1) * P) for i in range(min(MAXP, len(mapped[n]) // P))] for n in tested}
    rec = {n: [] for n in tested}
    for held in tested:
        webs, tot = {}, {}
        for a in AUTHORS:
            seen = Counter()
            for n in text:
                if REG[n][0] == a and ok(n, held):
                    seen.update(whole[n])
            webs[a] = web_of(seen, 2)
            tot[a] = web_total(webs[a])
        for a0, b0 in passages[held]:
            pr = sorted(pairs_count(mapped[held][a0:b0]))
            sc = {a: web_score(webs[a], pr, SMOOTHV, total=tot[a]) for a in AUTHORS}
            rec[held].append({"raw": sc, "cov": {a: sum(p in webs[a] for p in pr) / len(pr) for a in AUTHORS},
                              "ps": {a: pair_scores(webs[a], pr, tot[a]) for a in AUTHORS}})
    say("%d tested books, %d passages of %d words" % (len(tested), sum(len(v) for v in rec.values()), P))
    for held in tested:
        per_class = defaultdict(lambda: defaultdict(list))
        for other_b in tested:
            if other_b == held:
                continue
            for r in rec[other_b]:
                mu = mean(r["raw"].values())
                for a in AUTHORS:
                    per_class[REG[other_b][0]][a].append(r["raw"][a] - mu)
        off = {a: mean(mean(per_class[k][a]) for k in AUTHORS if per_class[k][a]) for a in AUTHORS}
        for r in rec[held]:
            adj = {a: r["raw"][a] - off[a] for a in AUTHORS}
            order = sorted(AUTHORS, key=lambda a: -adj[a])
            b, s2 = order[0], order[1]
            diffs = [x - y for x, y in zip(r["ps"][b], r["ps"][s2])]
            pos = sorted((d for d in diffs if d > 0), reverse=True)
            top = pos[:max(1, len(diffs) // 10)]
            r.update(adj=adj, find=b, second=s2, margin=adj[b] - adj[s2], coverage=r["cov"][b],
                     focus=sum(top) / sum(pos) if pos else 0.0, right=(b == REG[held][0]))
            del r["ps"]
    allp = [r for n in tested for r in rec[n]]
    say("\nunit 1 alone, %d-word passages: %.1f%% right (all passages)" % (P, 100 * mean(r["right"] for r in allp)))
    by = defaultdict(list)
    for n in tested:
        by[REG[n][0]].append(mean(r["right"] for r in rec[n]))
    say("   by author (book-weighted): " + ", ".join("%s %.0f" % (a[:4], 100 * mean(by[a])) for a in AUTHORS))

    say("\nPart 1: does the profile predict the errors? share right by third of each profile item (lowest third -> highest third)")
    for key in ("margin", "coverage", "focus"):
        vals = sorted(r[key] for r in allp)
        c1, c2 = vals[len(vals) // 3], vals[2 * len(vals) // 3]
        thirds = [[r["right"] for r in allp if r[key] <= c1], [r["right"] for r in allp if c1 < r[key] <= c2], [r["right"] for r in allp if r[key] > c2]]
        say("   %-9s %5.1f%%  %5.1f%%  %5.1f%%    (cuts %.3g / %.3g)" % (key, *(100 * mean(t) for t in thirds), c1, c2))
    mv = sorted(r["margin"] for r in allp)
    mcut = (mv[len(mv) // 3], mv[2 * len(mv) // 3])
    band = lambda m: 0 if m <= mcut[0] else (1 if m <= mcut[1] else 2)
    sym = {n: [AUTHORS.index(r["find"]) * 3 + band(r["margin"]) for r in rec[n]] for n in tested}
    NS = len(AUTHORS) * 3

    def pairs2(s):
        return [(x, x) for x in s] + list(zip(s, s[1:]))

    webs2 = {}
    for held in tested:
        cnt = {a: Counter() for a in AUTHORS}
        for n in tested:
            if ok(n, held):
                cnt[REG[n][0]].update(pairs2(sym[n]))
        webs2[held] = {a: web_of(c, 2) for a, c in cnt.items()}
    pickle.dump({"sym": sym, "mcut": mcut}, open(out + ".pkl", "wb"))

    say("\nPart 2: windows of K successive passages from one book (non-overlapping), right author?")
    say("   K    unit 1 (middle passage)   majority vote   sum of unit-1 scores   unit 2 on the findings")
    for K in (3, 5, 9):
        res = {k: [] for k in ("one", "vote", "sum", "u2")}
        for n in tested:
            true = REG[n][0]
            r = rec[n]
            for i in range(0, len(r) - K + 1, K):
                w = r[i:i + K]
                res["one"].append(w[K // 2]["find"] == true)
                res["vote"].append(Counter(x["find"] for x in w).most_common(1)[0][0] == true)
                tot = {a: sum(x["adj"][a] for x in w) for a in AUTHORS}
                res["sum"].append(max(tot, key=tot.get) == true)
                s2 = {a: web_score(webs2[n][a], pairs2(sym[n][i:i + K]), NS) for a in AUTHORS}
                res["u2"].append(max(s2, key=s2.get) == true)
        say("   %-3d  %5.1f%%                   %5.1f%%          %5.1f%%                 %5.1f%%   (%d windows)" % (
            K, *(100 * mean(res[k]) for k in ("one", "vote", "sum", "u2")), len(res["one"])))

    say("\nPart 3: does unit 2 correct unit 1's wrong passages from their neighbours?  (each passage judged from the K passages around it)")
    for K in (5, 9):
        h = K // 2
        fixed = broke = wrong = n_all = vote_fixed = vote_broke = 0
        for n in tested:
            true = REG[n][0]
            r = rec[n]
            for i in range(h, len(r) - h):
                w = r[i - h:i + h + 1]
                s2 = {a: web_score(webs2[n][a], pairs2(sym[n][i - h:i + h + 1]), NS) for a in AUTHORS}
                u2 = max(s2, key=s2.get)
                v = Counter(x["find"] for x in w).most_common(1)[0][0]
                was = r[i]["find"] == true
                n_all += 1
                wrong += not was
                fixed += (not was) and u2 == true
                broke += was and u2 != true
                vote_fixed += (not was) and v == true
                vote_broke += was and v != true
        say("   K=%d: of %d passages unit 1 is wrong on %d (%.1f%%); unit 2 fixes %d, breaks %d (net %+d, %.1f%% right after); majority vote fixes %d, breaks %d (net %+d)" % (
            K, n_all, wrong, 100 * wrong / n_all, fixed, broke, fixed - broke, 100 * (n_all - wrong + fixed - broke) / n_all, vote_fixed, vote_broke, vote_fixed - vote_broke))
    f.close()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
