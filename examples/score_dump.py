"""Score every known and stranger stream against every leave-one-book-out fold and save the scores.

    python3 -m examples.score_dump OUT.pkl [VECTORS.gz]

The slow half of examples/lobo_calibrate.py, done once: for each held-out book (32), the three authors' contexts are built
from the other books (books that share passages with it are left out too), then the held-out book's own streams and every
stranger source's streams are scored against them at each stream length. The analyses (examples/calib_analysis.py) then run on
the saved scores in seconds. Stranger sources are the same as in lobo_calibrate (alternating calibrate / test groups) plus
eleven more dated texts that only the era analysis uses (group "era").
LENS=200,600,1500 PER=60 (known streams per book) SPER=30 (per stranger source)
"""
import glob
import os
import pickle
import random
import sys

from examples.lobo_calibrate import B14, NLTK, NLTK_FILES
from examples.lobo_test import ALL, AUTHORS, BOOKS, U, body, usable
from vm.ingest import concepts_from, concept_of, load_vectors, web_from, words
from vm.scoring import web_score, web_total

ERA_FILES = ["austen-persuasion", "austen-sense", "bible-kjv", "blake-poems", "chesterton-brown", "chesterton-thursday",
             "milton-paradise", "shakespeare-caesar", "shakespeare-hamlet", "shakespeare-macbeth", "whitman-leaves"]


def main(out, vector_file=None):
    lens = [int(x) for x in os.environ.get("LENS", "200,600,1500").split(",")]
    per, sper = int(os.environ.get("PER", 60)), int(os.environ.get("SPER", 30))
    text = {n: body(glob.glob(U + "*" + p[2] + "*")[0]) for n, p in ALL.items()}
    allwords = [w for t in text.values() for w in t]
    vec = load_vectors(vector_file, set(allwords)) if vector_file else None
    # TABLE=own:clusters:vocab for a wider table (examples/scale_tests.py); SMOOTHV = the vocabulary size the score's smoothing
    # assumes (default: the number of concepts, as before)
    opts = dict(zip(("own", "clusters", "vocab"), map(int, os.environ["TABLE"].split(":")))) if os.environ.get("TABLE") else {}
    names, aliases, other = concepts_from(allwords, vectors=vec, limit=65535, **opts)
    smooth_vocab = int(os.environ.get("SMOOTHV", len(names)))
    cmap = lambda ts: [concept_of(t, names, aliases, other) for t in ts]
    mapped = {n: cmap(ts) for n, ts in text.items()}
    lines = open(glob.glob(U + "15304a71*")[0], errors="replace").read().split("\n")
    sources = [(w, words(" ".join(lines[a - 1:b]))) for w, (a, b) in B14.items()]
    sources += [("Aguilar 1", body(glob.glob(U + "6598e24c*")[0])), ("Aguilar 2", body(glob.glob(U + "86233d93*")[0]))]
    for f in NLTK_FILES:
        sources.append((f, words(open(NLTK + f + ".txt", errors="replace").read())[:40000]))
    sources.append(("Wonders anthology", body(glob.glob(U + "9237bbce*")[0])))
    sources.append(("J. L. Kipling", body(glob.glob(U + "ea9f1f13*")[0])))
    group = {n: ("cal" if i % 2 == 0 else "test") for i, (n, _) in enumerate(sources)}
    for f in ERA_FILES:                       # same order and groups as lobo_calibrate for everything above
        sources.append((f, words(open(NLTK + f + ".txt", errors="replace").read())[:40000]))
        group[f] = "era"
    rng = random.Random(11)
    pairs_of = lambda toks: sorted({(a, b) for a, b in zip(*(lambda m: (m, m[1:]))(cmap(toks))) if a != b})
    known = {(n, L): [pairs_of(text[n][s:s + L]) for s in (rng.randrange(len(text[n]) - L) for _ in range(per))]
             for n in BOOKS for L in lens}
    strange = {(n, L): [pairs_of(t[s:s + L]) for s in (rng.randrange(len(t) - L) for _ in range(sper))]
               for n, t in sources for L in lens}
    score = lambda webs, pairs: {a: web_score(webs[a], pairs, smooth_vocab, total=webs[a + "#"]) for a in AUTHORS}
    own, fold = {}, {}
    for i, held in enumerate(BOOKS):
        webs = {a: web_from([t for n, ts in mapped.items() if ALL[n][0] == a and usable(n, held) for t in ts], names, 1, 2)
                for a in AUTHORS}
        for a in AUTHORS:
            webs[a + "#"] = web_total(webs[a])
        for L in lens:
            own[(held, L)] = [score(webs, p) for p in known[(held, L)]]
            fold[(held, L)] = {n: [score(webs, p) for p in strange[(n, L)]] for n, _ in sources}
        print(f"fold {i + 1}/{len(BOOKS)} {held}", flush=True)
    pickle.dump({"lens": lens, "author": {n: p[0] for n, p in BOOKS.items()}, "kind": {n: p[1] for n, p in BOOKS.items()},
                 "groups": group, "own": own, "fold": fold, "table": "vectors" if vec else "neighbours"}, open(out, "wb"))
    print("saved", out)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
