"""Does grouping a vocabulary by word vectors beat grouping by neighbours?   python3 -m examples.embedding_test VECTORS.gz

Needs a word-vector text file (GloVe or word2vec text form, .gz fine) and the Gutenberg texts of examples/author_test.py
(edit TEXTS below to your paths). Two tasks, host-side scoring with the same web score the matcher uses:
  authors   3 contexts (Kipling, Dickens, Defoe), trained on one book each, streams from a second book of each
  books     6 contexts, trained on the first half of each of six books, streams from the second half
Table builders (all about 200 concepts, one table and mapping shared by the contexts):
  drop          the 200 commonest words, everything else dropped
  neighbours    100 own words + 98 clusters by what stands before and after, + a catch-all  (vm.ingest.concepts_from)
  vectors       the same with clusters by word vectors
  random        the same with every word put in a random cluster (does the grouping matter at all?)
  vectors+nb    clusters from the vectors and the neighbour counts together
Streams are the same for every builder, so builders are compared stream by stream (wins and losses, sign test).
MODE=same lets a concept follow itself in webs (a run of words from one group is then a pair the web knows).
"""
import glob
import os
import random
import sys
from math import comb

from examples.author_test import words
from vm.ingest import concepts_from, concept_of, load_vectors, names_from, web_from
from vm.scoring import web_score

U = "/mnt/user-data/uploads/"
AUTHORS = {"Kipling": ("4d7c7455", "67902ddd"), "Dickens": ("6ce273bf", "5ecfd003"), "Defoe": ("9cf9d055", "c0b9161e")}
BOOKS = {"Jungle": "4d7c7455", "Kim": "67902ddd", "Copperfield": "6ce273bf", "TwoCities": "5ecfd003",
         "Crusoe": "9cf9d055", "Moll": "c0b9161e"}
PER = int(os.environ.get("PER", 100))
SAME = os.environ.get("MODE") == "same"


def text(prefix):
    return words(glob.glob(U + prefix + "*")[0])


def sign_p(wins, losses):
    n = wins + losses
    if not n:
        return 1.0
    k = min(wins, losses)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def builders(train_all, vectors):
    out = {"drop": ("drop", names_from(train_all, 200))}
    out["neighbours"] = ("map", concepts_from(train_all))
    out["vectors"] = ("map", concepts_from(train_all, vectors=vectors))
    names, aliases, other = concepts_from(train_all)
    rng = random.Random(1)
    clusters = sorted({c for c in aliases.values()})
    out["random"] = ("map", (names, {w: rng.choice(clusters) for w in aliases}, other))
    return out


def mapper(kind, spec):
    if kind == "drop":
        return lambda t: t if t in spec else None
    names, aliases, other = spec
    return lambda t: concept_of(t, names, aliases, other)


def run_task(title, train, test, vectors, lengths=(200, 60)):
    train_all = [w for t in train.values() for w in t]
    table = builders(train_all, vectors)
    models = {}
    for label, (kind, spec) in table.items():
        names = spec if kind == "drop" else spec[0]
        f = mapper(kind, spec)
        webs = {c: web_from([m for m in map(f, t) if m], names, 1, 2, SAME) for c, t in train.items()}
        models[label] = (f, names, webs)
    rng = random.Random(5)
    for L in lengths:
        streams = [(c, t[s:s + L]) for c, t in test.items() for s in (rng.randrange(len(t) - L) for _ in range(PER))]
        hits = {}
        for label, (f, names, webs) in models.items():
            ok = []
            for truth, toks in streams:
                mapped = [m for m in map(f, toks) if m]
                pairs = sorted({(a, b) for a, b in zip(mapped, mapped[1:]) if SAME or a != b} if False else
                               {(a, b) for a, b in zip(mapped, mapped[1:])})
                sc = {c: web_score({k: list(v) for k, v in w.items()}, pairs, len(names)) for c, w in webs.items()}
                ok.append(max(sc, key=sc.get) == truth)
            hits[label] = ok
        print(f"\n{title}, {len(streams)} streams of {L} words ({len(test)} contexts)")
        for label, ok in hits.items():
            line = f"  {label:11} right {sum(ok):4} = {sum(ok) / len(ok):4.0%}"
            if label != "neighbours":
                w = sum(a and not b for a, b in zip(ok, hits["neighbours"]))
                l = sum(b and not a for a, b in zip(ok, hits["neighbours"]))
                line += f"   against neighbours: wins {w:3}, losses {l:3}, p = {sign_p(w, l):.2f}"
            print(line)


def main(vector_file):
    needed = set()
    texts = {n: text(p) for n, p in BOOKS.items()}
    for t in texts.values():
        needed |= set(t)
    vectors = load_vectors(vector_file, needed)
    print(f"vectors for {len(vectors)} of {len(needed)} distinct words; MODE={'same' if SAME else 'shipped'}")
    train = {a: text(t) for a, (t, _) in AUTHORS.items()}
    test = {a: text(e) for a, (_, e) in AUTHORS.items()}
    run_task("authors", train, test, vectors)
    books_train = {n: t[:len(t) // 2] for n, t in texts.items()}
    books_test = {n: t[len(t) // 2:] for n, t in texts.items()}
    run_task("books", books_train, books_test, vectors)


if __name__ == "__main__":
    main(sys.argv[1])
