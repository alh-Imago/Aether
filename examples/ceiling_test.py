"""How much does the 255-concept table cost?  python3 -m examples.ceiling_test [VECTORS.gz]

Same six books, same streams (seed 5, 100 per book) as examples/embedding_test.py, host side. Compared:
  naive Bayes, all words      a plain word-counting classifier on the whole vocabulary (no table limit)
  naive Bayes, concepts       the same classifier on the ~200-concept mapping (neighbour clusters, or vectors if given)
  web, all words              the pair web (vm.scoring.web_score) with every word its own name (no table limit)
  web, concepts               the pair web on the concept mapping (what the card can hold)
"""
import os
import random
import sys
from collections import Counter
from math import log

from examples.embedding_test import BOOKS, text
from vm.ingest import concepts_from, concept_of, load_vectors, web_from
from vm.scoring import web_score

PER = int(os.environ.get("PER", 100))


def nb_model(train, mapping):
    vocab = set()
    counts = {}
    for c, t in train.items():
        m = [x for x in map(mapping, t) if x]
        counts[c] = Counter(m)
        vocab |= set(counts[c])
    return counts, len(vocab)


def nb_pick(model, mapping, toks):
    counts, v = model
    m = [x for x in map(mapping, toks) if x]
    best, top = None, None
    for c, cnt in counts.items():
        tot = sum(cnt.values()) + v + 1
        s = sum(log((cnt[x] + 1) / tot) for x in m)
        if top is None or s > top:
            best, top = c, s
    return best


def web_model(train, mapping):
    allnames = {x for t in train.values() for x in map(mapping, t) if x}
    names = {n: i + 1 for i, n in enumerate(sorted(allnames))}
    webs = {c: web_from([x for x in map(mapping, t) if x], names, 1, 2) for c, t in train.items()}
    return names, webs


def web_pick(model, mapping, toks):
    names, webs = model
    m = [x for x in map(mapping, toks) if x in names]
    pairs = sorted(set(zip(m, m[1:])))
    sc = {c: web_score({k: list(v) for k, v in w.items()}, pairs, len(names)) for c, w in webs.items()}
    return max(sc, key=sc.get)


def main():
    texts = {n: text(p) for n, p in BOOKS.items()}
    train = {n: t[:len(t) // 2] for n, t in texts.items()}
    test = {n: t[len(t) // 2:] for n, t in texts.items()}
    allt = [w for t in train.values() for w in t]
    if len(sys.argv) > 1:
        vec = load_vectors(sys.argv[1], set().union(*map(set, texts.values())))
        names, aliases, other = concepts_from(allt, vectors=vec)
        label = "vector concepts"
    else:
        names, aliases, other = concepts_from(allt)
        label = "neighbour concepts"
    concept = lambda t: concept_of(t, names, aliases, other)
    word = lambda t: t
    models = {
        "naive Bayes, all words": (word, nb_model(train, word), nb_pick),
        f"naive Bayes, {label}": (concept, nb_model(train, concept), nb_pick),
        "web, all words": (word, web_model(train, word), web_pick),
        f"web, {label}": (concept, web_model(train, concept), web_pick),
    }
    rng = random.Random(5)
    for L in (200, 60):
        streams = [(c, t[s:s + L]) for c, t in test.items() for s in (rng.randrange(len(t) - L) for _ in range(PER))]
        print(f"\n{len(streams)} streams of {L} words (6 books)")
        for name, (f, model, pick) in models.items():
            ok = sum(pick(model, f, toks) == truth for truth, toks in streams)
            print(f"  {name:30} right {ok:4} = {ok / len(streams):4.0%}")


if __name__ == "__main__":
    main()
