"""Strangers test on the ten authors with real outsiders: 347 Gutenberg books (same era, 339 other authors) and 330 modern books.

    python3 -m examples.strangers_text VECTORS.gz GENRE_DIR GUTENBERG_DIR OUT.txt

Known: the 64 classic books of the ten authors, leave-one-book-out as always (passages of 600 words).  Strangers: passages from the outsider books,
scored against the ten authors' full webs (they never saw those books).  For each passage the profile of unit A: best (the best adjusted score), margin
(best minus second), coverage (share of the passage's pairs the best author's web has seen) and "combined" (margin and coverage as z-scores added;
z from the known passages).  A passage is CLAIMED (answered) when its statistic reaches a level; the level is set on a calibration half of the Gutenberg
authors (so that 10% of those strangers would be claimed) and never sees the test strangers: the other half of the Gutenberg authors and all modern books.
Also for windows of 5 successive passages (summed scores, mean coverage).  Reported per statistic: known passages called, of those right, strangers claimed
(same era / modern), and the area under the ROC curve (known against strangers, no level needed).
"""
import csv
import glob
import os
import sys
import zlib
from collections import Counter, defaultdict
from statistics import mean, pstdev

import numpy as np

from examples.lobo_test import OVERLAP, U, body
from examples.many_authors import AUTHORS, REG, read_text
from examples.scale_tests import pairs_count, web_of
from vm.ingest import concepts_from, concept_of, load_vectors, words
from vm.scoring import web_score, web_total

P = 600
SMOOTHV = 200
NEED = 14000          # words of an outsider book we use: passages from word 2000 on


def corpus(path, tag):
    meta = {r["id"]: r for r in csv.DictReader(open(os.path.join(path, "manifest.csv"), encoding="utf-8"))}
    out = {}
    for f in sorted(glob.glob(os.path.join(path, "*", "*.txt"))):
        bid = os.path.basename(f).split("_")[0]
        if bid in meta:
            t = open(f, encoding="utf-8", errors="replace").read()
            a, b = t.find("*** START OF"), t.find("*** END OF")
            if a >= 0:
                t = t[t.index("\n", a):b if b > a else len(t)]
            w = words(t)[:NEED]
            if len(w) >= NEED:
                out[tag + bid] = (meta[bid]["author"].lower(), w)
    return out


def auc(pos, neg):
    allv = sorted([(v, 1) for v in pos] + [(v, 0) for v in neg], key=lambda t: t[0])
    rank, i = {}, 0
    while i < len(allv):
        j = i
        while j + 1 < len(allv) and allv[j + 1][0] == allv[i][0]:
            j += 1
        rank[allv[i][0]] = (i + j) / 2 + 1
        i = j + 1
    r = sum(rank[v] for v in pos)
    return (r - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def prepare(vector_file, mdir, gdir, say, groups=None):
    """Builds every passage record (adjusted scores, coverage) for the known books and the outsiders."""
    classic = {n: body(glob.glob(U + "*" + src[1] + "*")[0]) if src[0] == "old" else read_text(src) for n, (a, g, src) in REG.items()}
    tested = [n for n in REG if len(classic[n]) >= 20000]
    gut, mod = corpus(gdir, "G"), corpus(mdir, "M")
    allwords = [w for t in classic.values() for w in t] + [w for d in (gut, mod) for _, ws in d.values() for w in ws]
    vec = load_vectors(vector_file, set(allwords))
    names, aliases, other = concepts_from(allwords, vectors=vec, limit=65535, own=500, clusters=6000, vocab=40000)
    del allwords
    cmap, ids = {}, {}

    def cid(t):
        v = cmap.get(t)
        if v is None:
            v = cmap[t] = ids.setdefault(concept_of(t, names, aliases, other), len(ids))
        return v

    mapped = {n: np.array([cid(t) for t in ts], dtype=np.int32) for n, ts in classic.items()}
    for d in (gut, mod):
        mapped.update({n: np.array([cid(t) for t in ws], dtype=np.int32) for n, (_, ws) in d.items()})
    author = {n: a for d in (gut, mod) for n, (a, _) in d.items()}
    del classic
    W = {n: pairs_count(mapped[n].tolist()) for n in tested}
    auth = lambda n: REG[n][0]
    ok = lambda n, held: n != held and frozenset((n, held)) not in OVERLAP

    def webs_for(held):
        webs, tot, cs = {}, {}, {}
        for a in AUTHORS:
            c = Counter()
            for n in tested:
                if auth(n) == a and (held is None or ok(n, held)):
                    c.update(W[n])
            cs[a] = c
            webs[a] = web_of(c, 2)
            tot[a] = web_total(webs[a])
        gw, gt = {}, {}
        for g in set((groups or {}).values()):
            c = Counter()
            for a in AUTHORS:
                if groups[a] == g:
                    c.update(cs[a])
            gw[g] = web_of(c, 2)
            gt[g] = web_total(gw[g])
        return webs, tot, gw, gt

    full = webs_for(None)

    def passage(wf, n, a0):
        webs, tot, gw, gt = wf
        pr = sorted(pairs_count(mapped[n][a0:a0 + P].tolist()))
        sc = {a: web_score(webs[a], pr, SMOOTHV, total=tot[a]) for a in AUTHORS}
        cov = {a: sum(p in webs[a] for p in pr) / len(pr) for a in AUTHORS}
        out = {"raw": sc, "cov": cov}
        if gw:
            out["graw"] = {g: web_score(gw[g], pr, SMOOTHV, total=gt[g]) for g in gw}
            out["gcov"] = {g: sum(p in gw[g] for p in pr) / len(pr) for g in gw}
        return out

    rec = {}
    for n in tested:
        wf = webs_for(n)
        rec[n] = [passage(wf, n, i * P) for i in range(min(60, len(mapped[n]) // P))]
    for n in list(gut) + list(mod):
        rec[n] = [passage(full, n, 2000 + i * P) for i in range(NEED // P - 3)]
    say("%d classic books (%d passages); %d Gutenberg outsiders (%d authors); %d modern outsiders (%d authors)" % (
        len(tested), sum(len(rec[n]) for n in tested), len(gut), len({author[n] for n in gut}), len(mod), len({author[n] for n in mod})))

    # offsets: class-balanced, cross-fitted over classic books; outsiders get the global offsets
    base = defaultdict(lambda: defaultdict(list))
    for n in tested:
        for r in rec[n]:
            mu = mean(r["raw"].values())
            for a in AUTHORS:
                base[auth(n)][a].append((n, r["raw"][a] - mu))
    glob_off = {a: mean(mean(v for _, v in base[k][a]) for k in AUTHORS) for a in AUTHORS}
    for held in rec:
        off = glob_off if held not in REG else {a: mean(mean(v for ob, v in base[k][a] if ob != held) for k in AUTHORS) for a in AUTHORS}
        for r in rec[held]:
            mu = mean(r["raw"].values())
            r["adj"] = {a: r["raw"][a] - mu - off[a] for a in AUTHORS}

    return {"rec": rec, "tested": tested, "gut": gut, "mod": mod, "author": author, "auth": auth}


def stats_of(rs):
    adj = {a: sum(r["adj"][a] for r in rs) for a in AUTHORS}
    order = sorted(AUTHORS, key=lambda a: -adj[a])
    b = order[0]
    return {"best": adj[b], "margin": adj[b] - adj[order[1]], "coverage": mean(r["cov"][b] for r in rs)}, b


def main(vector_file, mdir, gdir, out):
    f = open(out, "w")

    def say(s=""):
        print(s, flush=True)
        f.write(s + "\n")

    d = prepare(vector_file, mdir, gdir, say)
    rec, tested, gut, mod, author, auth = d["rec"], d["tested"], d["gut"], d["mod"], d["author"], d["auth"]
    for K in (1, 5):
        def units(books):
            out = []
            for n in books:
                for i in range(0, len(rec[n]) - K + 1, K):
                    s, b = stats_of(rec[n][i:i + K])
                    out.append((n, s, b))
            return out
        known = units(tested)
        z = {k: (mean(s[k] for _, s, _ in known), pstdev([s[k] for _, s, _ in known]) or 1.0) for k in ("margin", "coverage")}
        for _, s, _ in known:
            s["combined"] = sum((s[k] - z[k][0]) / z[k][1] for k in z)
        gut_u, mod_u = units(gut), units(mod)
        for _, s, _ in gut_u + mod_u:
            s["combined"] = sum((s[k] - z[k][0]) / z[k][1] for k in z)
        calib = [u for u in gut_u if zlib.crc32(author[u[0]].encode()) % 2 == 0]
        gtest = [u for u in gut_u if zlib.crc32(author[u[0]].encode()) % 2 == 1]
        say("\n=== %s: %d known units, %d calibration strangers, %d Gutenberg test strangers (other authors), %d modern strangers ===" % (
            "single 600-word passages" if K == 1 else "windows of 5 passages (3,000 words)", len(known), len(calib), len(gtest), len(mod_u)))
        say("   %-9s %10s %9s | %-12s %-12s | ROC area vs same-era / modern" % ("statistic", "known", "of those", "same-era", "modern"))
        say("   %-9s %10s %9s | %-12s %-12s |" % ("", "called", "right", "claimed", "claimed"))
        for key in ("best", "margin", "coverage", "combined"):
            vals = sorted(u[1][key] for u in calib)
            thr = vals[int(0.9 * len(vals))]
            called = [u for u in known if u[1][key] >= thr]
            right = mean(auth(u[0]) == u[2] for u in called) if called else float("nan")
            say("   %-9s %9.1f%% %8.1f%% | %10.1f%%  %10.1f%%  | %.3f / %.3f" % (
                key, 100 * len(called) / len(known), 100 * right,
                100 * mean(u[1][key] >= thr for u in gtest), 100 * mean(u[1][key] >= thr for u in mod_u),
                auc([u[1][key] for u in known], [u[1][key] for u in gtest]), auc([u[1][key] for u in known], [u[1][key] for u in mod_u])))
    f.close()


if __name__ == "__main__":
    main(*sys.argv[1:5])
