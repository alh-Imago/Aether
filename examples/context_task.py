"""Does an ordered web pick out the right context better than bags of words?  python3 -m examples.context_task

Controlled test, made-up language, so the answer is only about the mechanism. K contexts share one
vocabulary of V words. Each context has its own directed "what follows what" graph: every word has a
few favoured successors. A stream is a walk on one context's graph, with some random words mixed in.
Training: a long walk per context goes through vm/ingest.py (names and web from text). Test: short
streams (L words); each method picks a context. Methods:
  bag      count the words each context's training text has (order ignored)
  unordered pairs (a,b) and (b,a) treated the same
  ordered  the web's ordered pairs, the Session matcher: shared / union
  weighted ordered pairs, scored by web strength, agreeing with its lean
  bigram   full counts, naive Bayes on word pairs (the unquantised reference; what the 3-bit web gives up)
Each row: % of streams given the right context, 300 streams per cell of the table.
"""
import random
from collections import Counter
from math import log

from vm.ingest import names_from, web_from

V, K, FAN = 60, 6, 3
WORDS = [f"w{i}" for i in range(V)]


def make_contexts(rng):
    return [{w: rng.sample(WORDS, FAN) for w in WORDS} for _ in range(K)]


def walk(graph, n, rng, noise):
    out, w = [], rng.choice(WORDS)
    for _ in range(n):
        out.append(w)
        w = rng.choice(WORDS) if rng.random() < noise else rng.choice(graph[w])
    return out


def classify(stream, models, how):
    pairs = list(zip(stream, stream[1:]))
    scores = []
    for m in models:
        if how == "bag":
            s = sum(m["bag"][w] for w in stream) / max(1, sum(m["bag"].values()))
        elif how == "unordered":
            keys = {frozenset(p) for p in pairs}
            s = len(keys & m["unordered"]) / max(1, len(keys | m["unordered"]))
        elif how == "ordered":
            keys = set(pairs)
            s = len(keys & set(m["web"])) / max(1, len(keys | set(m["web"])))
        elif how == "weighted":
            s = 0
            for p in pairs:
                if p in m["web"]:
                    st, lean = m["web"][p]
                    s += st + (1 if lean > 0 else 0)
        else:
            s = sum(log((m["pairs"][p] + 0.1) / (m["from"][p[0]] + 0.1 * V)) for p in pairs)
        scores.append(s)
    return max(range(len(models)), key=scores.__getitem__)


def train(graph, rng, n=1500):
    text = walk(graph, n, rng, 0.0)
    names = names_from(text, 255)
    web = web_from(text, names, window=1, min_count=1)
    pair_counts = Counter(zip(text, text[1:]))
    return {"bag": Counter(text), "web": web, "unordered": {frozenset(p) for p in web},
            "pairs": pair_counts, "from": Counter(a for a, _ in zip(text, text[1:]))}


def accuracy(models, graphs, L, noise, rng, how, shuffled=False, n=300):
    right = 0
    for _ in range(n):
        k = rng.randrange(K)
        s = walk(graphs[k], L, rng, noise)
        if shuffled:
            rng.shuffle(s)
        right += classify(s, models, how) == k
    return 100 * right // n


def main():
    rng = random.Random(7)
    graphs = make_contexts(rng)
    models = [train(g, rng) for g in graphs]
    methods = ("bag", "unordered", "ordered", "weighted", "bigram")
    for noise in (0.0, 0.2, 0.4):
        print(f"\n{int(noise * 100)}% random words mixed in; {K} contexts, {V} shared words, each word followed by {FAN}")
        print(f"{'stream length':>14}" + "".join(f"{m:>11}" for m in methods) + f"{'ordered, shuffled':>20}")
        for L in (3, 5, 8, 12, 20, 40):
            row = [accuracy(models, graphs, L, noise, random.Random(L), m) for m in methods]
            sh = accuracy(models, graphs, L, noise, random.Random(L), "ordered", shuffled=True)
            print(f"{L:>14}" + "".join(f"{r:>10}%" for r in row) + f"{sh:>19}%")


def mirrored():
    """Two contexts with the same word pairs but opposite direction: only order can tell them apart."""
    global K
    rng = random.Random(11)
    forward = {w: rng.sample(WORDS, FAN) for w in WORDS}
    back = {w: [] for w in WORDS}
    for a, outs in forward.items():
        for b in outs:
            back[b].append(a)
    back = {w: (outs or [rng.choice(WORDS)]) for w, outs in back.items()}
    graphs, K = [forward, back], 2
    models = [train(g, rng) for g in graphs]
    methods = ("bag", "unordered", "ordered", "weighted", "bigram")
    print("\nmirror contexts: same pairs, opposite direction (2 contexts; 50% is guessing)")
    for noise in (0.0, 0.3):
        print(f"{int(noise * 100)}% random words mixed in")
        print(f"{'stream length':>14}" + "".join(f"{m:>11}" for m in methods))
        for L in (3, 5, 8, 12, 20, 40):
            row = [accuracy(models, graphs, L, noise, random.Random(L), m) for m in methods]
            print(f"{L:>14}" + "".join(f"{r:>10}%" for r in row))


if __name__ == "__main__":
    main()
    mirrored()
