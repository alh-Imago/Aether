"""Two questions about how big the library and the table should be.

    python3 -m examples.scale_tests curve VECTORS.gz OUT.txt     accuracy against training text per author
    python3 -m examples.scale_tests width VECTORS.gz OUT.txt     accuracy against the number of concepts in the table

Both use the leave-one-book-out test of examples/lobo_test.py (32 books, Kipling / Dickens / Defoe, books that share
passages left out of each other's training, offsets cross-fitted from the other held-out books) with the same streams.

curve:  every author's context is built from at most CAP words, chosen at random in 2,000-word pieces from that author's
        usable books (the same cap for all three, so size cannot decide the answer). CAPS = 10000,25000,...; "all" = no cap.
        Capped points are repeated REPEATS times with different pieces and averaged.
width:  the table is rebuilt with a different number of concepts (own commonest words + k-means clusters of the rest of
        the vocabulary + the catch-all; the 8-bit table is 100 + 98 + 1 = 199). The web is the same ordered-pair web.
        Reported per width: accuracy, how many pairs a context holds, how full the table x table grid is, the share of a
        held-out stream's pairs the right author's web has seen ("coverage"), and the share of observed pairs thrown away
        because they were seen only once (min_count 2). Variants: min_count 1; and the smoothing of the score fixed at 200
        concepts instead of growing with the table.
"""
import glob
import os
import random
import sys
import zlib
from collections import Counter, defaultdict
from math import log2
from statistics import mean

from examples.lobo_test import ALL, AUTHORS, BOOKS, U, body, usable
from sim.grid import STRENGTH_MAX
from vm.ingest import concepts_from, concept_of, load_vectors
from vm.scoring import web_score, web_total

CHUNK = 2000


def pairs_count(tokens):
    return Counter((a, b) for a, b in zip(tokens, tokens[1:]) if a != b)


def web_of(counter, min_count):
    """{(a, b): (strength, 0)} exactly as vm.ingest.web_from computes the strength (lean is not used by the score)."""
    return {p: (max(1, min(STRENGTH_MAX, int(log2(n)) + 1)), 0) for p, n in counter.items() if n >= min_count}


def load(vector_file):
    text = {n: body(glob.glob(U + "*" + p[2] + "*")[0]) for n, p in ALL.items()}
    allwords = [w for t in text.values() for w in t]
    vec = load_vectors(vector_file, set(allwords)) if vector_file else None
    return text, allwords, vec


def streams_of(text, lens, per):
    rng = random.Random(11)                    # the same draws as examples/lobo_test.py
    return {(n, L): [(s, s + L) for s in (rng.randrange(len(text[n]) - L) for _ in range(per))] for n in BOOKS for L in lens}


def evaluate(raw, L):
    """Share right per held-out book, raw and with cross-fitted offsets (as lobo_test.py). raw[(held, L)] = [{author: score}]."""
    right, right_raw = {}, {}
    for held in BOOKS:
        true = BOOKS[held][0]
        per_class = defaultdict(lambda: defaultdict(list))
        for other in BOOKS:
            if other == held:
                continue
            for sc in raw[(other, L)]:
                mu = mean(sc.values())
                for a in AUTHORS:
                    per_class[BOOKS[other][0]][a].append(sc[a] - mu)
        off = {a: mean(mean(per_class[k][a]) for k in AUTHORS) for a in AUTHORS}
        n = len(raw[(held, L)])
        right[held] = sum(max(sc, key=lambda a: sc[a] - off[a]) == true for sc in raw[(held, L)]) / n
        right_raw[held] = sum(max(sc, key=sc.get) == true for sc in raw[(held, L)]) / n
    return right, right_raw


def summary(right):
    by = defaultdict(list)
    for n, r in right.items():
        by[BOOKS[n][0]].append(r)
    return mean(x for v in by.values() for x in v), {a: mean(v) for a, v in by.items()}


def fmt(right):
    allr, by = summary(right)
    return f"{allr:5.1%}  " + " ".join(f"{a[:3]} {by[a]:4.0%}" for a in AUTHORS)


def curve(vector_file, out):
    caps = [int(x) if x != "all" else None for x in os.environ.get("CAPS", "10000,25000,50000,100000,200000,400000,all").split(",")]
    lens = [int(x) for x in os.environ.get("LENS", "600,1500").split(",")]
    per, repeats = int(os.environ.get("PER", 60)), int(os.environ.get("REPEATS", 2))
    text, allwords, vec = load(vector_file)
    names, aliases, other = concepts_from(allwords, vectors=vec)
    mapped = {n: [concept_of(t, names, aliases, other) for t in ts] for n, ts in text.items()}
    chunks = {n: [pairs_count(ts[i:i + CHUNK]) for i in range(0, len(ts), CHUNK)] for n, ts in mapped.items()}
    pos = streams_of(text, lens, per)
    qs = {k: [sorted(pairs_count(mapped[k[0]][a:b])) for a, b in v] for k, v in pos.items()}
    f = open(out, "w")

    def say(s=""):
        print(s, flush=True)
        f.write(s + "\n")
    say(f"learning curve: {len(BOOKS)} books, table {len(names)} concepts, streams {lens}, {per} per book, repeats {repeats}")
    for cap in caps:
        reps = 1 if cap is None else repeats
        results = {L: [] for L in lens}
        used = []
        for rep in range(reps):
            raw = {}
            sizes = defaultdict(list)
            for held in BOOKS:
                webs, tot = {}, {}
                for a in AUTHORS:
                    pool = [(n, i) for n in ALL if ALL[n][0] == a and usable(n, held) for i in range(len(chunks[n]))]
                    if cap is not None:
                        random.Random(1000 * rep + zlib.crc32(held.encode()) % 997 + AUTHORS.index(a)).shuffle(pool)
                        pool = pool[:cap // CHUNK]
                    seen = Counter()
                    for n, i in pool:
                        seen.update(chunks[n][i])
                    webs[a] = web_of(seen, 2)
                    tot[a] = web_total(webs[a])
                    sizes[a].append(len(pool) * CHUNK)
                for L in lens:
                    raw[(held, L)] = [{a: web_score(webs[a], p, len(names), total=tot[a]) for a in AUTHORS} for p in qs[(held, L)]]
            for L in lens:
                results[L].append(evaluate(raw, L)[0])
            used.append({a: mean(v) for a, v in sizes.items()})
        label = "all" if cap is None else f"{cap:,}"
        say(f"\ncap {label} words per author (average actually used: " +
            ", ".join(f"{a} {mean(u[a] for u in used):,.0f}" for a in AUTHORS) + ")")
        for L in lens:
            books = {n: mean(r[n] for r in results[L]) for n in BOOKS}
            say(f"   {L:5d}-word streams: " + fmt(books))
    f.close()


def width(vector_file, out):
    lens = [int(x) for x in os.environ.get("LENS", "600,1500").split(",")]
    per = int(os.environ.get("PER", 60))
    configs = [tuple(int(y) for y in x.split(":")) for x in os.environ.get(
        "CONFIGS", "100:98:4000,100:400:10000,200:1000:20000,300:3000:30000,500:6000:40000,1000:10000:50000,"
                   "2000:0:2000,5000:0:5000,20000:0:20000").split(",")]
    text, allwords, vec = load(vector_file)
    pos = streams_of(text, lens, per)
    f = open(out, "w")

    def say(s=""):
        print(s, flush=True)
        f.write(s + "\n")
    say(f"table width: {len(BOOKS)} books, streams {lens}, {per} per book; config = own words : clusters : vocabulary clustered")
    for own, clusters, vocab in configs:
        names, aliases, other = concepts_from(allwords, own=own, clusters=clusters, vocab=vocab, vectors=vec, limit=65535)
        n = len(names)
        mapped = {b: [concept_of(t, names, aliases, other) for t in ts] for b, ts in text.items()}
        book_pairs = {b: pairs_count(ts) for b, ts in mapped.items()}
        qs = {k: [pairs_count(mapped[k[0]][a:b]) for a, b in v] for k, v in pos.items()}
        qs = {k: [sorted(c) for c in v] for k, v in qs.items()}
        ofother = sum(1 for t in allwords if concept_of(t, names, aliases, other) == other) / len(allwords)
        say(f"\n=== {own} own words : {clusters} clusters : vocab {vocab}  ->  {n} concepts "
            f"({n.bit_length()} bits; {ofother:.1%} of word tokens fall in the catch-all)")
        variants = [("min 2", 2, n), ("min 1", 1, n), ("min 2, smoothing as at 200 concepts", 2, 200)]
        for label, mc, vsm in variants:
            raw, stat = {}, defaultdict(list)
            for held in BOOKS:
                webs, tot = {}, {}
                for a in AUTHORS:
                    seen = Counter()
                    for b in ALL:
                        if ALL[b][0] == a and usable(b, held):
                            seen.update(book_pairs[b])
                    webs[a] = web_of(seen, mc)
                    tot[a] = web_total(webs[a])
                    if label == "min 2":
                        stat["pairs"].append(len(webs[a]))
                        stat["seen"].append(len(seen))
                for L in lens:
                    raw[(held, L)] = [{a: web_score(webs[a], p, vsm, total=tot[a]) for a in AUTHORS} for p in qs[(held, L)]]
                    if L == lens[-1] and label != "min 2, smoothing as at 200 concepts":
                        w = webs[BOOKS[held][0]]
                        for p in qs[(held, L)]:
                            stat["cover" + label].append(sum(1 for x in p if x in w) / max(1, len(p)))
            if label == "min 2":
                np_, ns = mean(stat["pairs"]), mean(stat["seen"])
                say(f"   a context holds {np_:,.0f} pairs of the {n * n:,} possible ({np_ / (n * n):.3%}); "
                    f"{1 - np_ / ns:.0%} of the pairs seen are dropped as seen once")
            say(f"   {label}: coverage of a stream's pairs by the right author's web {mean(stat['cover' + label]):.0%}"
                if "cover" + label in stat else f"   {label}:")
            for L in lens:
                r, rr = evaluate(raw, L)
                say(f"      {L:5d} words  with offsets {fmt(r)}   raw {summary(rr)[0]:.1%}")
    f.close()


def width_clean(vector_file, out):
    """The width test without the small leak of the first one: there the table (which words are concepts, which words share
    a cluster) was built from all the text including the held-out book. Here the books are split into two halves (every
    other book within each author), the table is built from one half only and the books of the OTHER half are held out and
    tested against it, then the other way round. A word the table has never seen goes to the catch-all, as new text would."""
    lens = [int(x) for x in os.environ.get("LENS", "600,1500").split(",")]
    per = int(os.environ.get("PER", 60))
    configs = [tuple(int(y) for y in x.split(":")) for x in os.environ.get(
        "CONFIGS", "100:98:4000,200:1000:20000,500:6000:40000,1000:10000:50000,5000:0:5000,20000:0:20000,50000:0:50000").split(",")]
    text, allwords, vec = load(vector_file)
    pos = streams_of(text, lens, per)
    half = {}
    for a in AUTHORS:
        for i, n in enumerate(n for n in BOOKS if BOOKS[n][0] == a):
            half[n] = i % 2
    f = open(out, "w")

    def say(s=""):
        print(s, flush=True)
        f.write(s + "\n")
    say(f"table width, table built without the held-out book (two halves): {len(BOOKS)} books, streams {lens}, {per} per book")
    say("   halves: " + "; ".join(f"{h}: " + ", ".join(n for n in BOOKS if half[n] == h) for h in (0, 1)))
    variants = [("smoothing grows with the table (as the code does now)", 2, None),
                ("smoothing fixed as at 200 concepts", 2, 200), ("smoothing fixed, pairs seen once kept (min 1)", 1, 200)]
    for own, clusters, vocab in configs:
        res = {v[0]: {L: {} for L in lens} for v in variants}
        sizes, grid, cover, kept = [], [], [], []
        for h in (0, 1):
            table_words = [w for n, ts in text.items() if half.get(n, 9) != 1 - h for w in ts]   # this half + train-only books
            names, aliases, other = concepts_from(table_words, own=own, clusters=clusters, vocab=vocab, vectors=vec, limit=65535)
            n = len(names)
            sizes.append(n)
            mapped = {b: [concept_of(t, names, aliases, other) for t in ts] for b, ts in text.items()}
            book_pairs = {b: pairs_count(ts) for b, ts in mapped.items()}
            test = [b for b in BOOKS if half[b] == 1 - h]       # held out here; the table never saw them
            qs = {(b, L): [sorted(pairs_count(mapped[b][x:y])) for x, y in pos[(b, L)]] for b in test for L in lens}
            for label, mc, vsm in variants:
                raw = {}
                for held in BOOKS:
                    if held not in test:
                        continue
                    webs, tot = {}, {}
                    for a in AUTHORS:
                        seen = Counter()
                        for b in ALL:
                            if ALL[b][0] == a and usable(b, held):
                                seen.update(book_pairs[b])
                        webs[a] = web_of(seen, mc)
                        tot[a] = web_total(webs[a])
                        if mc == 2 and vsm is None:
                            grid.append(len(webs[a]) / (n * n))
                            kept.append(len(webs[a]) / len(seen))
                    if mc == 2 and vsm is None:
                        w = webs[BOOKS[held][0]]
                        cover += [sum(1 for x in p if x in w) / max(1, len(p)) for p in qs[(held, lens[-1])]]
                    for L in lens:
                        raw[(held, L)] = [{a: web_score(webs[a], p, vsm or n, total=tot[a]) for a in AUTHORS} for p in qs[(held, L)]]
                # offsets need the other held-out books' streams in the SAME table, so cross-fit within this half
                for L in lens:
                    r = evaluate_subset(raw, L, test)
                    res[label][L].update(r)
        say(f"\n=== {own} own words : {clusters} clusters : vocab {vocab}  ->  {sizes[0]} and {sizes[1]} concepts "
            f"({max(sizes).bit_length()} bits); a context holds {1 - mean(kept):.0%} of pairs fewer than seen (seen once dropped), "
            f"{mean(grid):.3%} of the grid; coverage of a stream's pairs {mean(cover):.0%}")
        for label, _, _ in variants:
            for L in lens:
                say(f"   {label:55s} {L:5d} words  {fmt(res[label][L])}")
    f.close()


def evaluate_subset(raw, L, books):
    """evaluate() for held-out books in `books` only; offsets come from the other books of that set."""
    right = {}
    for held in books:
        true = BOOKS[held][0]
        per_class = defaultdict(lambda: defaultdict(list))
        for other in books:
            if other == held:
                continue
            for sc in raw[(other, L)]:
                mu = mean(sc.values())
                for a in AUTHORS:
                    per_class[BOOKS[other][0]][a].append(sc[a] - mu)
        off = {a: mean(mean(per_class[k][a]) for k in AUTHORS) for a in AUTHORS}
        right[held] = sum(max(sc, key=lambda a: sc[a] - off[a]) == true for sc in raw[(held, L)]) / len(raw[(held, L)])
    return right


if __name__ == "__main__":
    {"curve": curve, "width": width, "clean": width_clean}[sys.argv[1]](sys.argv[2] if sys.argv[2] != "-" else None, sys.argv[3])
