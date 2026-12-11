"""A second table with independent knowledge: genres learned from MODERN books by 280 different authors.

    python3 -m examples.genre_table VECTORS.gz GENRE_DIR OUT.txt        GENRE_DIR = the unzipped genres.zip (kind folders + manifest.csv)

Table G: eleven word-pair webs (13-bit table), one per genre tag of Alan's Calibre library (fantasy, fiction, historical, horror, military,
mystery, romance, scifi, stories, western, ya), from 330 modern books (30 per genre, at most 2 per author, first 50,000 words of each;
the tags are Calibre's, so noisy: "fiction" is mostly category romance, "historical" includes political non-fiction).  Table A: the ten
classic authors' webs as before.  The two tables have NOTHING in common but the concept table: G never saw a classic author, A never a
modern book.
Passages of 600 words; every held-out book is scored by webs that never saw it (nor, for G, any book by the same author).
Part 1  genre recognition on the modern books (leave-one-book-out, same-author books left out).
Part 2  what genre G takes each classic author's passages for.
Unit 2 now has eleven classes: the ten classic authors and MODERN.  Its symbols: A's finding (+margin band) and, in the A+G variant, G's.
Part 3  steady source, 5 passages of one book: share right for classic books, for modern books, and balanced.
Part 4  the source switches (12 passages, then 12 of a different one: classic -> modern, modern -> classic): share right by position.
"""
import csv
import glob
import os
import random
import sys
from collections import Counter, defaultdict
from statistics import mean

import numpy as np

from examples.lobo_test import OVERLAP, U, body
from examples.many_authors import AUTHORS, REG, read_text
from examples.scale_tests import pairs_count, web_of
from vm.ingest import concepts_from, concept_of, load_vectors, words
from vm.scoring import web_score, web_total

P = 600
SMOOTHV = 200
MODERN_WORDS = 50000
RUN = 12
STREAMS = int(os.environ.get("STREAMS", 200))
MOD = "MODERN"
CLASSES = tuple(AUTHORS) + (MOD,)


def main(vector_file, gdir, out):
    f = open(out, "w")

    def say(s=""):
        print(s, flush=True)
        f.write(s + "\n")

    # ---- texts (words dropped as soon as they are mapped)
    classic_words = {n: body(glob.glob(U + "*" + src[1] + "*")[0]) if src[0] == "old" else read_text(src) for n, (a, g, src) in REG.items()}
    tested = [n for n in REG if len(classic_words[n]) >= 20000]
    meta = {r["id"]: r for r in csv.DictReader(open(os.path.join(gdir, "manifest.csv"), encoding="utf-8"))}
    modern_words, kind_of, author_of = {}, {}, {}
    for path in sorted(glob.glob(os.path.join(gdir, "*", "*.txt"))):
        bid = os.path.basename(path).split("_")[0]
        m = meta.get(bid)
        if not m:
            continue
        name = "M" + bid
        modern_words[name] = words(open(path, encoding="utf-8", errors="replace").read())[:MODERN_WORDS]
        kind_of[name], author_of[name] = m["kind"], m["author"].lower()
    modern = [n for n in modern_words if len(modern_words[n]) >= 20000]
    GENRES = tuple(sorted(set(kind_of[n] for n in modern)))
    allwords = [w for t in classic_words.values() for w in t] + [w for n in modern for w in modern_words[n]]
    vec = load_vectors(vector_file, set(allwords))
    names, aliases, other = concepts_from(allwords, vectors=vec, limit=65535, own=500, clusters=6000, vocab=40000)
    del allwords
    cmap, ids = {}, {}

    def cid(t):
        v = cmap.get(t)
        if v is None:
            c = concept_of(t, names, aliases, other)
            v = cmap[t] = ids.setdefault(c, len(ids))
        return v

    mapped = {n: np.array([cid(t) for t in ts], dtype=np.int32) for n, ts in classic_words.items()}
    mapped.update({n: np.array([cid(t) for t in modern_words[n]], dtype=np.int32) for n in modern})
    del classic_words, modern_words
    W = {n: pairs_count(m.tolist()) for n, m in mapped.items()}
    say("%d classic books, %d modern books in %d genres (%d authors), %d concepts" % (len(tested), len(modern), len(GENRES), len({author_of[n] for n in modern}), len(names)))
    auth = lambda n: REG[n][0]
    ok_c = lambda n, held: n != held and frozenset((n, held)) not in OVERLAP

    # ---- genre webs: totals per genre, minus excluded books when a modern book is held out
    gtot = {g: Counter() for g in GENRES}
    for n in modern:
        gtot[kind_of[n]].update(W[n])
    gweb_full = {g: web_of(gtot[g], 2) for g in GENRES}
    gT_full = {g: web_total(gweb_full[g]) for g in GENRES}

    def genre_webs(held):
        ex = [n for n in modern if n == held or author_of[n] == author_of[held]]
        webs, tot = {}, {}
        for g in GENRES:
            exg = [n for n in ex if kind_of[n] == g]
            if not exg:
                webs[g], tot[g] = gweb_full[g], gT_full[g]
            else:
                c = gtot[g].copy()
                for n in exg:
                    c.subtract(W[n])
                webs[g] = web_of(+c, 2)
                tot[g] = web_total(webs[g])
        return webs, tot

    def classic_webs(held):
        webs, tot = {}, {}
        for a in AUTHORS:
            c = Counter()
            for n in tested:
                if auth(n) == a and (held is None or ok_c(n, held)):
                    c.update(W[n])
            webs[a] = web_of(c, 2)
            tot[a] = web_total(webs[a])
        return webs, tot

    def passages_of(n, count, start=0):
        return [(start + i * P, start + (i + 1) * P) for i in range(min(count, (len(mapped[n]) - start) // P))]

    rec = {}
    A_full = classic_webs(None)
    G_full = (gweb_full, gT_full)
    for n in tested:
        wa, ta = classic_webs(n)
        rec[n] = []
        for a0, b0 in passages_of(n, 60):
            pr = sorted(pairs_count(mapped[n][a0:b0].tolist()))
            rec[n].append({"A": {a: web_score(wa[a], pr, SMOOTHV, total=ta[a]) for a in AUTHORS},
                           "G": {g: web_score(G_full[0][g], pr, SMOOTHV, total=G_full[1][g]) for g in GENRES}})
    for n in modern:
        wg, tg = genre_webs(n)
        rec[n] = []
        for a0, b0 in passages_of(n, 20, start=2000):
            pr = sorted(pairs_count(mapped[n][a0:b0].tolist()))
            rec[n].append({"A": {a: web_score(A_full[0][a], pr, SMOOTHV, total=A_full[1][a]) for a in AUTHORS},
                           "G": {g: web_score(wg[g], pr, SMOOTHV, total=tg[g]) for g in GENRES}})
    say("%d classic passages, %d modern passages of %d words" % (sum(len(rec[n]) for n in tested), sum(len(rec[n]) for n in modern), P))

    # ---- offsets (class-balanced, cross-fitted over held-out books) and findings
    def offsets(key, books, classes, truth, exclude_self=True):
        per = defaultdict(lambda: defaultdict(list))
        for n in books:
            for r in rec[n]:
                mu = mean(r[key].values())
                for c in classes:
                    per[truth(n)][c].append(r[key][c] - mu)
        return per

    def off_from(per, classes, skip=None):
        return {c: mean(mean(per[k][c]) for k in classes if per[k][c]) for c in classes}

    perA = offsets("A", tested, AUTHORS, auth)
    gen = lambda n: kind_of[n]
    perG = offsets("G", modern, GENRES, gen)
    offA_global = off_from(perA, AUTHORS)
    offG_global = off_from(perG, GENRES)
    for key, classes, books, truth, glob_off in (("A", AUTHORS, tested, auth, offA_global), ("G", GENRES, modern, gen, offG_global)):
        for held in books:
            per = defaultdict(lambda: defaultdict(list))
            for ob in books:
                if ob == held or (key == "G" and author_of[ob] == author_of[held]):
                    continue
                for r in rec[ob]:
                    mu = mean(r[key].values())
                    for c in classes:
                        per[truth(ob)][c].append(r[key][c] - mu)
            off = off_from(per, classes)
            for r in rec[held]:
                mu = mean(r[key].values())
                r["adj" + key] = {c: r[key][c] - mu - off[c] for c in classes}
        other_books = modern if key == "A" else tested
        for n in other_books:
            for r in rec[n]:
                mu = mean(r[key].values())
                r["adj" + key] = {c: r[key][c] - mu - glob_off[c] for c in classes}
    for key, classes, books in (("A", AUTHORS, tested), ("G", GENRES, modern)):
        ms = sorted((lambda v: v[0] - v[1])(sorted(r["adj" + key].values(), reverse=True)) for n in books for r in rec[n])
        cut = (ms[len(ms) // 3], ms[2 * len(ms) // 3])
        for n in rec:
            for r in rec[n]:
                v = sorted(r["adj" + key].values(), reverse=True)
                best = max(classes, key=lambda c: r["adj" + key][c])
                m = v[0] - v[1]
                r["f" + key] = best
                r["s" + key] = classes.index(best) * 3 + (0 if m <= cut[0] else (1 if m <= cut[1] else 2))

    say("\nPart 1: genre recognition on modern books, single 600-word passages (chance %.0f%%): %.1f%% right" % (
        100 / len(GENRES), 100 * mean(r["fG"] == kind_of[n] for n in modern for r in rec[n])))
    by = defaultdict(list)
    for n in modern:
        by[kind_of[n]].append(mean(r["fG"] == kind_of[n] for r in rec[n]))
    say("   by genre (books): " + ", ".join("%s %.0f%%" % (g, 100 * mean(v)) for g, v in sorted(by.items())))
    conf = Counter((kind_of[n], r["fG"]) for n in modern for r in rec[n] if r["fG"] != kind_of[n])
    say("   commonest mix-ups: " + ", ".join("%s->%s %d" % (a, b, c) for (a, b), c in conf.most_common(6)))

    say("\nPart 2: what genre each classic author's passages are taken for (%)")
    say("   %-11s %s" % ("", " ".join("%-7s" % g[:7] for g in GENRES)))
    for a in AUTHORS:
        c = Counter(r["fG"] for n in tested if auth(n) == a for r in rec[n])
        t = sum(c.values())
        say("   %-11s %s" % (a, " ".join("%-7s" % ("%.0f" % (100 * c[g] / t)) for g in GENRES)))
    c = Counter(r["fG"] for n in modern for r in rec[n])
    say("   (modern books' own findings: " + ", ".join("%s %.0f" % (g[:4], 100 * c[g] / sum(c.values())) for g in GENRES) + ")")
    say("   unit A on modern books: modern passages' margin band 'confident' %.0f%% vs classic %.0f%%" % (
        100 * mean(r["sA"] % 3 == 2 for n in modern for r in rec[n]), 100 * mean(r["sA"] % 3 == 2 for n in tested for r in rec[n])))

    # ---- unit 2 with eleven classes
    NA, NG = 30, 3 * len(GENRES)

    def pA(rs):
        s = [r["sA"] for r in rs]
        return [(x, x) for x in s] + list(zip(s, s[1:]))

    def pAG(rs):
        a = [r["sA"] for r in rs]
        g = [NA + r["sG"] for r in rs]
        return [(x, x) for x in a + g] + list(zip(a, a[1:])) + list(zip(g, g[1:])) + list(zip(a, g))

    label = lambda n: auth(n) if n in REG else MOD
    cA = {n: Counter(pA(rec[n])) for n in rec}
    cAG = {n: Counter(pAG(rec[n])) for n in rec}

    def excluded(n, held):
        if n == held:
            return True
        if n in REG and held in REG:
            return not ok_c(n, held)
        if n not in REG and held not in REG:
            return author_of[n] == author_of[held]
        return False

    def u2webs(*held):
        ca = {c: Counter() for c in CLASSES}
        cag = {c: Counter() for c in CLASSES}
        for n in rec:
            if any(excluded(n, h) for h in held):
                continue
            ca[label(n)].update(cA[n]); cag[label(n)].update(cAG[n])
        return {c: web_of(v, 2) for c, v in ca.items()}, {c: web_of(v, 2) for c, v in cag.items()}

    rng = random.Random(5)
    say("\nPart 3: steady source, 5 passages of one book, eleven classes (ten authors + MODERN): share right")
    res = {"u2 (A)": defaultdict(list), "u2 (A+G)": defaultdict(list)}
    cache = {}
    for n in list(rec):
        if len(rec[n]) < 5:
            continue
        w2 = cache.setdefault(n, u2webs(n))
        kind = "classic" if n in REG else "modern"
        for i in range(0, len(rec[n]) - 4, 5):
            w = rec[n][i:i + 5]
            s = {c: web_score(w2[0][c], pA(w), NA) for c in CLASSES}
            res["u2 (A)"][kind].append(max(s, key=s.get) == label(n))
            s = {c: web_score(w2[1][c], pAG(w), NA + NG) for c in CLASSES}
            res["u2 (A+G)"][kind].append(max(s, key=s.get) == label(n))
    for m, d in res.items():
        say("   %-10s classic books %.1f%%   modern books %.1f%%   balanced %.1f%%   (%d + %d windows)" % (
            m, 100 * mean(d["classic"]), 100 * mean(d["modern"]), 50 * (mean(d["classic"]) + mean(d["modern"])), len(d["classic"]), len(d["modern"])))

    say("\nPart 4: %d streams, 12 passages then 12 of a different source; share right (11 classes), reader sees the last 5 passages" % (2 * STREAMS))
    methods = ("u2 (A)", "u2 (A+G)")
    hit = {m: defaultdict(list) for m in methods}
    pre = {m: [] for m in methods}
    settle = {m: [] for m in methods}
    done = 0
    while done < 2 * STREAMS:
        classic_first = done % 2 == 0
        x = rng.choice(tested if classic_first else modern)
        y = rng.choice(modern if classic_first else tested)
        if len(rec[x]) < RUN or len(rec[y]) < RUN:
            continue
        sx = rng.randrange(len(rec[x]) - RUN + 1)
        sy = rng.randrange(len(rec[y]) - RUN + 1)
        stream = rec[x][sx:sx + RUN] + rec[y][sy:sy + RUN]
        truth = [label(x)] * RUN + [label(y)] * RUN
        w2 = u2webs(x, y)
        wins = {m: [] for m in methods}
        for t in range(2 * RUN):
            w = stream[max(0, t - 4):t + 1]
            s = {c: web_score(w2[0][c], pA(w), NA) for c in CLASSES}
            wins["u2 (A)"].append(max(s, key=s.get) == truth[t])
            s = {c: web_score(w2[1][c], pAG(w), NA + NG) for c in CLASSES}
            wins["u2 (A+G)"].append(max(s, key=s.get) == truth[t])
        for m in methods:
            pre[m] += wins[m][4:RUN]
            for lag in range(RUN):
                hit[m][min(lag, 5)].append(wins[m][RUN + lag])
            settle[m].append(next((i for i in range(RUN, 2 * RUN - 1) if wins[m][i] and wins[m][i + 1]), 2 * RUN) - RUN)
        done += 1
    say("   %-10s %-8s %6s %6s %6s %6s %6s %7s   %s" % ("reader", "before", "lag 0", "lag 1", "lag 2", "lag 3", "lag 4", "lag 5+", "passages until right twice"))
    for m in methods:
        say("   %-10s %6.1f%%  %5.1f%% %5.1f%% %5.1f%% %5.1f%% %5.1f%% %6.1f%%   %.1f" % (
            m, 100 * mean(pre[m]), *(100 * mean(hit[m][k]) for k in range(6)), mean(settle[m])))
    f.close()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
