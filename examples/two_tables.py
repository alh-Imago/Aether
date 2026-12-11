"""Two independent tables beside the author table: kinds of writing from a CLASSIC-era library (Gutenberg) and genres from MODERN books.

    python3 -m examples.two_tables VECTORS.gz GENRE_DIR GUTENBERG_DIR OUT.txt

Table A  ten classic authors (as before).
Table K  six kinds of writing (novel, stories, essays, travel, history, memoir) from 360 Gutenberg books by 351 other authors (first 50,000 words).
Table M  eleven genres (fantasy, horror, ...) from 330 modern books by 278 authors (first 50,000 words).
None of the three has seen a book of another (nor, in K and M, a book by the held-out book's author).  Held-out books: all 64 classic books, every
second Gutenberg book, every second modern book; passages of 600 words (60 / 20 / 20 per book), each scored by webs that never saw its book.
Unit 2 now has twelve classes: the ten authors, GUT (an outsider of the same era) and MOD (an outsider of another era), and reads
A's finding alone, A + K, A + M, or A + K + M (pairs inside each table's findings and across tables at the same passage).
Part 1  kind recognition on the Gutenberg books.   Part 2  what kind K takes each classic author for.
Part 3  steady source, 5 passages of one book: share right for classic, GUT and MOD books and balanced.
Part 4  the source changes (12 passages, then 12 of another source): share right by position, for classic <-> GUT (same era) and classic <-> MOD.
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
BOOK_WORDS = 50000
RUN = 12
STREAMS = int(os.environ.get("STREAMS", 150))
GUT, MOD = "GUT", "MOD"
CLASSES = tuple(AUTHORS) + (GUT, MOD)


def load_corpus(path, manifest_key):
    meta = {r["id"]: r for r in csv.DictReader(open(os.path.join(path, "manifest.csv"), encoding="utf-8"))}
    out = {}
    for f in sorted(glob.glob(os.path.join(path, "*", "*.txt"))):
        bid = os.path.basename(f).split("_")[0]
        m = meta.get(bid)
        if m:
            t = open(f, encoding="utf-8", errors="replace").read()
            a, b = t.find("*** START OF"), t.find("*** END OF")
            if a >= 0:
                t = t[t.index("\n", a):b if b > a else len(t)]
            out[manifest_key + bid] = (m["kind"], m["author"].lower(), words(t)[:BOOK_WORDS])
    return out


def main(vector_file, mdir, gdir, out):
    f = open(out, "w")

    def say(s=""):
        print(s, flush=True)
        f.write(s + "\n")

    classic_words = {n: body(glob.glob(U + "*" + src[1] + "*")[0]) if src[0] == "old" else read_text(src) for n, (a, g, src) in REG.items()}
    tested = [n for n in REG if len(classic_words[n]) >= 20000]
    mod_raw = load_corpus(mdir, "M")
    gut_raw = load_corpus(gdir, "G")
    mod = [n for n in mod_raw if len(mod_raw[n][2]) >= 20000]
    gut = [n for n in gut_raw if len(gut_raw[n][2]) >= 20000]
    kind, author = {}, {}
    for n in mod:
        kind[n], author[n] = mod_raw[n][0], mod_raw[n][1]
    for n in gut:
        kind[n], author[n] = gut_raw[n][0], gut_raw[n][1]
    KK = tuple(sorted({kind[n] for n in gut}))
    MM = tuple(sorted({kind[n] for n in mod}))
    allwords = [w for t in classic_words.values() for w in t] + [w for n in mod for w in mod_raw[n][2]] + [w for n in gut for w in gut_raw[n][2]]
    vec = load_vectors(vector_file, set(allwords))
    names, aliases, other = concepts_from(allwords, vectors=vec, limit=65535, own=500, clusters=6000, vocab=40000)
    del allwords
    cmap, ids = {}, {}

    def cid(t):
        v = cmap.get(t)
        if v is None:
            v = cmap[t] = ids.setdefault(concept_of(t, names, aliases, other), len(ids))
        return v

    mapped = {n: np.array([cid(t) for t in ts], dtype=np.int32) for n, ts in classic_words.items()}
    mapped.update({n: np.array([cid(t) for t in mod_raw[n][2]], dtype=np.int32) for n in mod})
    mapped.update({n: np.array([cid(t) for t in gut_raw[n][2]], dtype=np.int32) for n in gut})
    del classic_words, mod_raw, gut_raw
    W = {n: pairs_count(m.tolist()) for n, m in mapped.items()}
    say("%d classic books; %d Gutenberg books (%d kinds, %d authors); %d modern books (%d genres, %d authors); %d concepts" % (
        len(tested), len(gut), len(KK), len({author[n] for n in gut}), len(mod), len(MM), len({author[n] for n in mod}), len(names)))
    auth = lambda n: REG[n][0]
    ok_c = lambda n, held: n != held and frozenset((n, held)) not in OVERLAP
    corp = {"K": (gut, KK), "M": (mod, MM)}
    tot, full = {}, {}
    for key, (books, classes) in corp.items():
        tot[key] = {g: Counter() for g in classes}
        for n in books:
            tot[key][kind[n]].update(W[n])
        full[key] = {g: web_of(tot[key][g], 2) for g in classes}
    fullT = {key: {g: web_total(w) for g, w in full[key].items()} for key in full}

    def table_webs(key, held):
        books, classes = corp[key]
        if held not in books:
            return full[key], fullT[key]
        ex = [n for n in books if n == held or author[n] == author[held]]
        webs, tt = {}, {}
        for g in classes:
            exg = [n for n in ex if kind[n] == g]
            if not exg:
                webs[g], tt[g] = full[key][g], fullT[key][g]
            else:
                c = tot[key][g].copy()
                for n in exg:
                    c.subtract(W[n])
                webs[g] = web_of(+c, 2)
                tt[g] = web_total(webs[g])
        return webs, tt

    def author_webs(held):
        webs, tt = {}, {}
        for a in AUTHORS:
            c = Counter()
            for n in tested:
                if auth(n) == a and (held not in REG or ok_c(n, held)):
                    c.update(W[n])
            webs[a] = web_of(c, 2)
            tt[a] = web_total(webs[a])
        return webs, tt

    A_full = author_webs(None)
    held_gut = gut[::2]
    held_mod = mod[::2]
    rec = {}
    plan = [(n, 60, 0) for n in tested] + [(n, 20, 2000) for n in held_gut + held_mod]
    for n, count, start in plan:
        wa, ta = author_webs(n) if n in REG else A_full
        wk, tk = table_webs("K", n)
        wm, tm = table_webs("M", n)
        rec[n] = []
        for i in range(min(count, (len(mapped[n]) - start) // P)):
            pr = sorted(pairs_count(mapped[n][start + i * P:start + (i + 1) * P].tolist()))
            rec[n].append({"A": {a: web_score(wa[a], pr, SMOOTHV, total=ta[a]) for a in AUTHORS},
                           "K": {g: web_score(wk[g], pr, SMOOTHV, total=tk[g]) for g in KK},
                           "M": {g: web_score(wm[g], pr, SMOOTHV, total=tm[g]) for g in MM}})
    say("%d classic passages, %d Gutenberg passages, %d modern passages of %d words" % (
        sum(len(rec[n]) for n in tested), sum(len(rec[n]) for n in held_gut), sum(len(rec[n]) for n in held_mod), P))
    label = lambda n: auth(n) if n in REG else (GUT if n in gut else MOD)

    # offsets and findings: each table is balanced over its own training class; cross-fitted over the books that have a label for it
    def classes_truth(key):
        return {"A": (AUTHORS, tested, auth), "K": (KK, held_gut, lambda n: kind[n]), "M": (MM, held_mod, lambda n: kind[n])}[key]

    for key in ("A", "K", "M"):
        classes, books, truth = classes_truth(key)
        base = defaultdict(lambda: defaultdict(list))
        for n in books:
            for r in rec[n]:
                mu = mean(r[key].values())
                for c in classes:
                    base[truth(n)][c].append((n, r[key][c] - mu))
        for held in rec:
            per = {k: {c: [v for ob, v in base[k][c] if ob != held and (key == "A" or author[ob] != author.get(held))] for c in classes} for k in base}
            off = {c: mean(mean(per[k][c]) for k in per if per[k][c]) for c in classes}
            for r in rec[held]:
                mu = mean(r[key].values())
                r["adj" + key] = {c: r[key][c] - mu - off[c] for c in classes}
        ms = sorted((lambda v: v[0] - v[1])(sorted(r["adj" + key].values(), reverse=True)) for n in books for r in rec[n])
        cut = (ms[len(ms) // 3], ms[2 * len(ms) // 3])
        for n in rec:
            for r in rec[n]:
                v = sorted(r["adj" + key].values(), reverse=True)
                best = max(classes, key=lambda c: r["adj" + key][c])
                r["f" + key] = best
                r["s" + key] = classes.index(best) * 3 + (0 if v[0] - v[1] <= cut[0] else (1 if v[0] - v[1] <= cut[1] else 2))

    say("\nPart 1: kind recognition on Gutenberg books (every second book held out), single passages (chance %.0f%%): %.1f%% right" % (
        100 / len(KK), 100 * mean(r["fK"] == kind[n] for n in held_gut for r in rec[n])))
    by = defaultdict(list)
    for n in held_gut:
        by[kind[n]].append(mean(r["fK"] == kind[n] for r in rec[n]))
    say("   by kind: " + ", ".join("%s %.0f%%" % (g, 100 * mean(v)) for g, v in sorted(by.items())))
    conf = Counter((kind[n], r["fK"]) for n in held_gut for r in rec[n] if r["fK"] != kind[n])
    say("   commonest mix-ups: " + ", ".join("%s->%s %d" % (a, b, c) for (a, b), c in conf.most_common(6)))
    say("\nPart 2: what kind K takes each classic author's passages for (%)")
    say("   %-11s %s" % ("", " ".join("%-7s" % g[:7] for g in KK)))
    for a in AUTHORS:
        c = Counter(r["fK"] for n in tested if auth(n) == a for r in rec[n])
        t = sum(c.values())
        say("   %-11s %s" % (a, " ".join("%-7s" % ("%.0f" % (100 * c[g] / t)) for g in KK)))
    c = Counter(r["fK"] for n in held_mod for r in rec[n])
    say("   %-11s %s" % ("modern books", " ".join("%-7s" % ("%.0f" % (100 * c[g] / sum(c.values()))) for g in KK)))

    NA, NK, NM = 30, 3 * len(KK), 3 * len(MM)
    off_tok = {"A": 0, "K": NA, "M": NA + NK}

    def pairs_for(rs, tables):
        seqs = {t: [off_tok[t] + r["s" + t] for r in rs] for t in tables}
        out = [(x, x) for s in seqs.values() for x in s]
        for s in seqs.values():
            out += list(zip(s, s[1:]))
        ts = list(tables)
        for i in range(len(ts)):
            for j in range(i + 1, len(ts)):
                out += list(zip(seqs[ts[i]], seqs[ts[j]]))
        return out

    variants = {"A": ("A",), "A+K": ("A", "K"), "A+M": ("A", "M"), "A+K+M": ("A", "K", "M")}
    vocab = {"A": NA, "A+K": NA + NK, "A+M": NA + NK + NM, "A+K+M": NA + NK + NM}
    counts = {v: {n: Counter(pairs_for(rec[n], t)) for n in rec} for v, t in variants.items()}

    def excluded(n, held):
        if n == held:
            return True
        if n in REG and held in REG:
            return not ok_c(n, held)
        if n not in REG and held not in REG:
            return author[n] == author[held]
        return False

    def u2(*held):
        res = {}
        for v in variants:
            acc = {c: Counter() for c in CLASSES}
            for n in rec:
                if not any(excluded(n, h) for h in held):
                    acc[label(n)].update(counts[v][n])
            res[v] = {c: web_of(x, 2) for c, x in acc.items()}
        return res

    def decide(webs, rs):
        out = {}
        for v, t in variants.items():
            s = {c: web_score(webs[v][c], pairs_for(rs, t), vocab[v]) for c in CLASSES}
            out[v] = max(s, key=s.get)
        return out

    say("\nPart 3: steady source, 5 passages of one book, twelve classes (ten authors, GUT, MOD): share right")
    res = {v: defaultdict(list) for v in variants}
    for n in rec:
        if len(rec[n]) < 5:
            continue
        w = u2(n)
        kindname = "classic" if n in REG else ("GUT" if n in gut else "MOD")
        for i in range(0, len(rec[n]) - 4, 5):
            d = decide(w, rec[n][i:i + 5])
            for v in variants:
                res[v][kindname].append(d[v] == label(n))
    for v in variants:
        d = res[v]
        say("   %-6s classic %.1f%%   GUT %.1f%%   MOD %.1f%%   balanced %.1f%%   (%d / %d / %d windows)" % (
            v, 100 * mean(d["classic"]), 100 * mean(d["GUT"]), 100 * mean(d["MOD"]),
            100 * mean([mean(d["classic"]), mean(d["GUT"]), mean(d["MOD"])]), len(d["classic"]), len(d["GUT"]), len(d["MOD"])))

    rng = random.Random(5)

    def read_stream(stream, truth, w, with_reset):
        """Readers: plain (last 5) and reset (drop the old context when two successive confident findings agree on a new one)."""
        wins = {v: [] for v in variants}
        wins_r = {v: [] for v in variants}
        fires = {v: [] for v in variants}
        start = {v: 0 for v in variants}
        cur = {v: {} for v in variants}
        for t in range(len(stream)):
            d = decide(w, stream[max(0, t - 4):t + 1])
            for v in variants:
                wins[v].append(d[v] == truth[t])
            if not with_reset:
                continue
            for v, tabs in variants.items():
                if t >= 1:
                    for tb in tabs:
                        r0, r1 = stream[t - 1], stream[t]
                        if r0["s" + tb] % 3 == 2 and r1["s" + tb] % 3 == 2 and r0["f" + tb] == r1["f" + tb]:
                            old = cur[v].get(tb)
                            cur[v][tb] = r1["f" + tb]
                            if old is not None and old != r1["f" + tb] and start[v] < t - 1:
                                start[v] = t - 1
                                fires[v].append(t)
                                break
            for v in variants:
                wins_r[v].append(decide_one(w, v, stream[max(start[v], t - 4):t + 1]) == truth[t])
        return wins, wins_r, fires

    def decide_one(webs, v, rs):
        s = {c: web_score(webs[v][c], pairs_for(rs, variants[v]), vocab[v]) for c in CLASSES}
        return max(s, key=s.get)

    say("\nPart 4: the source changes after 12 passages; reader sees the last 5, plain or with the reset rule; share right (twelve classes)")
    for title, pools in (("classic <-> GUT (same era)", (tested, held_gut)), ("classic <-> MOD (another era)", (tested, held_mod))):
        hit = {v: defaultdict(list) for v in variants}
        hit_r = {v: defaultdict(list) for v in variants}
        pre = {v: [] for v in variants}
        pre_r = {v: [] for v in variants}
        settle = {v: [] for v in variants}
        settle_r = {v: [] for v in variants}
        fb = {v: [0, 0] for v in variants}
        done = 0
        while done < STREAMS:
            first_classic = done % 2 == 0
            x = rng.choice(pools[0] if first_classic else pools[1])
            y = rng.choice(pools[1] if first_classic else pools[0])
            if len(rec[x]) < RUN or len(rec[y]) < RUN or (x in REG and y in REG):
                continue
            stream = rec[x][rng.randrange(len(rec[x]) - RUN + 1):][:RUN] + rec[y][rng.randrange(len(rec[y]) - RUN + 1):][:RUN]
            truth = [label(x)] * RUN + [label(y)] * RUN
            w = u2(x, y)
            wins, wins_r, fires = read_stream(stream, truth, w, True)
            for v in variants:
                for W_, H_, P_, S_ in ((wins, hit, pre, settle), (wins_r, hit_r, pre_r, settle_r)):
                    P_[v] += W_[v][4:RUN]
                    for lag in range(RUN):
                        H_[v][min(lag, 5)].append(W_[v][RUN + lag])
                    S_[v].append(next((i for i in range(RUN, 2 * RUN - 1) if W_[v][i] and W_[v][i + 1]), 2 * RUN) - RUN)
                for t in fires[v]:
                    fb[v][t >= RUN] += 1
            done += 1
        say("\n   %s, %d streams" % (title, STREAMS))
        say("   %-12s %-8s %6s %6s %6s %6s %6s %7s   %s" % ("reader", "before", "lag 0", "lag 1", "lag 2", "lag 3", "lag 4", "lag 5+", "until right twice  [resets wrong before / after switch]"))
        for v in variants:
            say("   %-12s %6.1f%%  %5.1f%% %5.1f%% %5.1f%% %5.1f%% %5.1f%% %6.1f%%   %.1f" % (
                v, 100 * mean(pre[v]), *(100 * mean(hit[v][k]) for k in range(6)), mean(settle[v])))
            say("   %-12s %6.1f%%  %5.1f%% %5.1f%% %5.1f%% %5.1f%% %5.1f%% %6.1f%%   %.1f  [%d / %d]" % (
                v + " +reset", 100 * mean(pre_r[v]), *(100 * mean(hit_r[v][k]) for k in range(6)), mean(settle_r[v]), *fb[v]))

    say("\nPart 5: steady source (no switch), 12 passages of one book, plain vs reset: share right at passages 5-12, and false resets per stream")
    steady = {v: [[], [], 0] for v in variants}
    nst = 0
    for n in rng.sample(list(rec), min(len(rec), 150)):
        if len(rec[n]) < RUN:
            continue
        st = rec[n][:RUN]
        w = u2(n)
        wins, wins_r, fires = read_stream(st, [label(n)] * RUN, w, True)
        nst += 1
        for v in variants:
            steady[v][0] += wins[v][4:]
            steady[v][1] += wins_r[v][4:]
            steady[v][2] += len(fires[v])
    for v in variants:
        say("   %-6s plain %.1f%%   reset %.1f%%   false resets %.2f per stream (%d streams)" % (v, 100 * mean(steady[v][0]), 100 * mean(steady[v][1]), steady[v][2] / nst, nst))
    f.close()


if __name__ == "__main__":
    main(*sys.argv[1:5])
