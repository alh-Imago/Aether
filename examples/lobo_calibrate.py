"""Clear best, calibrated honestly.   python3 -m examples.lobo_calibrate [VECTORS.gz]   (none: neighbour clusters)

Builds on examples/lobo_test.py (33 books, three authors, one book held out at a time). For each held-out book the
offsets and the clear-best margin (90% target) are learned from streams of the OTHER books (each scored with its own
leave-one-out contexts) and, in one variant, from stranger streams; then the held-out book's streams (known) and a
separate group of stranger writers are tested. Strangers: the eleven other Book 14 writers, Aguilar (2 volumes),
seven NLTK Gutenberg writers (40,000 words each), a multi-writer anthology and J. L. Kipling (Rudyard's father); alternate sources calibrate and test, so no writer is on both sides.
Two calibrations are compared: from known streams only, and from known plus calibration strangers.
LENS=200,600,1500 PER=60 (known streams per book) SPER=30 (per stranger source)
"""
import glob
import os
import random
import sys
from collections import Counter, defaultdict
from statistics import mean

from examples.lobo_test import ALL, AUTHORS, BOOKS, U, body, usable
from vm.ingest import concepts_from, concept_of, load_vectors, web_from, words
from vm.scoring import web_score, web_total

NLTK = "/tmp/nltk/gutenberg/"
B14 = {"Hogg": (1344, 1943), "Irving": (1944, 2436), "Hawthorne": (2437, 2829), "Poe": (2830, 3544), "Brown": (3545, 4056),
       "Stockton": (4504, 4844), "Twain": (4845, 5240), "Harte": (5241, 5669), "Hardy": (5670, 6635), "James": (6636, 8010),
       "Stevenson": (8011, 8831)}
NLTK_FILES = ["austen-emma", "chesterton-ball", "edgeworth-parents", "melville-moby_dick", "carroll-alice", "bryant-stories",
              "burgess-busterbrown"]


def margin_for(rows, target=0.9, min_called=5):
    rows = sorted(rows, key=lambda r: -r[0])
    found, right = None, 0
    for i, (lead, ok) in enumerate(rows):
        right += ok
        if not (i + 1 < len(rows) and rows[i + 1][0] == lead) and i + 1 >= min_called and right / (i + 1) >= target:
            found = lead
    return found


def main(vector_file=None):
    lens = [int(x) for x in os.environ.get("LENS", "200,600,1500").split(",")]
    per, sper = int(os.environ.get("PER", 60)), int(os.environ.get("SPER", 30))
    text = {n: body(glob.glob(U + "*" + p[2] + "*")[0]) for n, p in ALL.items()}
    allwords = [w for t in text.values() for w in t]
    vec = load_vectors(vector_file, set(allwords)) if vector_file else None
    names, aliases, other = concepts_from(allwords, vectors=vec)
    cmap = lambda ts: [concept_of(t, names, aliases, other) for t in ts]
    mapped = {n: cmap(ts) for n, ts in text.items()}
    # stranger sources, alternating calibration / test
    lines = open(glob.glob(U + "15304a71*")[0], errors="replace").read().split("\n")
    sources = [(w, words(" ".join(lines[a - 1:b]))) for w, (a, b) in B14.items()]
    sources += [("Aguilar 1", body(glob.glob(U + "6598e24c*")[0])), ("Aguilar 2", body(glob.glob(U + "86233d93*")[0]))]
    for f in NLTK_FILES:
        sources.append((f, words(open(NLTK + f + ".txt", errors="replace").read())[:40000]))
    # added in December: a multi-writer anthology (calibrates) and Kipling's father (tests: same family name, same India)
    sources.append(("Wonders anthology", body(glob.glob(U + "9237bbce*")[0])))
    sources.append(("J. L. Kipling", body(glob.glob(U + "ea9f1f13*")[0])))
    group = {n: ("cal" if i % 2 == 0 else "test") for i, (n, _) in enumerate(sources)}
    print(f"{len(BOOKS)} books, {len(sources)} stranger sources ({sum(g == 'cal' for g in group.values())} calibrate, "
          f"{sum(g == 'test' for g in group.values())} test); table: {'vectors' if vec else 'neighbours'}")
    rng = random.Random(11)
    pairs_of = lambda toks: sorted({(a, b) for a, b in zip(*(lambda m: (m, m[1:]))(cmap(toks))) if a != b})
    known = {(n, L): [pairs_of(text[n][s:s + L]) for s in (rng.randrange(len(text[n]) - L) for _ in range(per))]
             for n in BOOKS for L in lens}
    strange = {(n, L): [pairs_of(t[s:s + L]) for s in (rng.randrange(len(t) - L) for _ in range(sper))]
               for n, t in sources for L in lens}
    score = lambda webs, pairs: {a: web_score(webs[a], pairs, len(names), total=webs[a + "#"]) for a in AUTHORS}
    own, fold_scores = {}, {}                  # own[(book, L)]: scores with the book's own LOO contexts
    for held in BOOKS:
        webs = {a: web_from([t for n, ts in mapped.items() if ALL[n][0] == a and usable(n, held) for t in ts], names, 1, 2)
                for a in AUTHORS}
        for a in AUTHORS:
            webs[a + "#"] = web_total(webs[a])
        for L in lens:
            own[(held, L)] = [score(webs, p) for p in known[(held, L)]]
            fold_scores[(held, L)] = {n: [score(webs, p) for p in known_p] for n, known_p in
                                      (((n, strange[(n, L)]) for n, _ in sources))}
    for L in lens:
        tot = defaultdict(float)
        by_author = defaultdict(lambda: defaultdict(float))
        src_total, src_claimed, src_as = Counter(), Counter(), defaultdict(Counter)
        for held in BOOKS:
            true = BOOKS[held][0]
            per_class = defaultdict(lambda: defaultdict(list))
            for ob in BOOKS:
                if ob != held:
                    for sc in own[(ob, L)]:
                        mu = mean(sc.values())
                        for a in AUTHORS:
                            per_class[BOOKS[ob][0]][a].append(sc[a] - mu)
            off = {a: mean(mean(per_class[k][a]) for k in AUTHORS) for a in AUTHORS}

            def lead(sc):
                v = sorted(((x - off[c], c) for c, x in sc.items()), reverse=True)
                return v[0][0] - v[1][0], v[0][1]
            known_rows = [(lead(sc)[0], lead(sc)[1] == BOOKS[ob][0]) for ob in BOOKS if ob != held for sc in own[(ob, L)]]
            cal_str = [(lead(sc)[0], False) for n, _ in sources if group[n] == "cal" for sc in fold_scores[(held, L)][n]]
            test_known = own[(held, L)]
            test_str_named = [(n, sc) for n, _ in sources if group[n] == "test" for sc in fold_scores[(held, L)][n]]
            test_str = [sc for _, sc in test_str_named]
            for label, rows in (("known only", known_rows), ("with strangers", known_rows + cal_str)):
                m = margin_for(rows)
                called = [lead(sc)[1] == true for sc in test_known if m is not None and lead(sc)[0] >= m]
                claimed = sum(m is not None and lead(sc)[0] >= m for sc in test_str)
                if label == "with strangers":
                    for n, sc in test_str_named:
                        src_total[n] += 1
                        if m is not None and lead(sc)[0] >= m:
                            src_claimed[n] += 1; src_as[n][lead(sc)[1]] += 1
                for d in (tot, by_author[true]):
                    d[label + " called"] += len(called); d[label + " right"] += sum(called)
                    d[label + " claimed"] += claimed; d[label + " nomargin"] += m is None
            for d in (tot, by_author[true]):
                d["streams"] += len(test_known); d["strangers"] += len(test_str)
                d["top right"] += sum(lead(sc)[1] == true for sc in test_known)
        print(f"\n--- streams of {L} words: {int(tot['streams'])} known streams ({len(BOOKS)} books), {int(tot['strangers'])} stranger streams ---")
        print(f"top score right {tot['top right'] / tot['streams']:.0%}")
        for label in ("known only", "with strangers"):
            c, r, s = tot[label + " called"], tot[label + " right"], tot[label + " claimed"]
            print(f"calibrated on {label}: clear best called for {c / tot['streams']:.0%} of known streams, {r / max(c, 1):.0%} of those right; "
                  f"claimed for {s / tot['strangers']:.1%} of strangers; no margin in {int(tot[label + ' nomargin'])} of {len(BOOKS)} folds; "
                  f"right out of everything called (known + strangers as tested): {r / max(c + s, 1):.0%}")
        print("   strangers claimed, by source (calibrated with strangers; claimed as): " + "; ".join(
            f"{n} {src_claimed[n] / src_total[n]:.0%}" + (f" ({', '.join(f'{a} {c}' for a, c in src_as[n].most_common())})" if src_claimed[n] > src_total[n] * 0.3 else "")
            for n in sorted(src_total, key=lambda n: -src_claimed[n] / src_total[n])))
        for a in AUTHORS:
            d = by_author[a]
            print(f"   {a}: top right {d['top right'] / d['streams']:.0%}; with strangers: called {d['with strangers called'] / d['streams']:.0%}, "
                  f"right {d['with strangers right'] / max(d['with strangers called'], 1):.0%}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
