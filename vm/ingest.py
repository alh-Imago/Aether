"""Fill the table of meanings and the web from text, instead of waiting for the cells to learn it.

names_from(tokens, size)      the most common tokens become the table (number 1.. for each, 8 bits so
                              at most 255); everything else is dropped by the caller or mapped to "#n".
web_from(tokens, names, window)
                              for every token and the ones up to `window` places after it, count the
                              ordered pair (earlier, later). Strength 1..7 comes from how often the pair
                              occurred (log scale); lean -8..+7 from which order is the commoner one
                              (pair a-then-b against b-then-a), so the web holds direction, not just company.
The result is {(a, b): [strength, lean]}, the same shape as Session.web, and `table_text` gives the
text the Context box takes. Nothing here runs the cells; it is the fast way to give a web a start.
"""
from collections import Counter
from math import log2

from sim.grid import LEAN_MAX, LEAN_MIN, STRENGTH_MAX


def names_from(tokens, size=200):
    if not 1 <= size <= 255:
        raise ValueError("a table holds 1 to 255 meanings (8-bit values)")
    common = [t for t, _ in Counter(tokens).most_common(size)]
    return {t: i + 1 for i, t in enumerate(sorted(common))}


def table_text(names):
    return "\n".join(f"{name} = {number}" for name, number in sorted(names.items(), key=lambda kv: kv[1]))


def web_from(tokens, names, window=1, min_count=2, allow_same=False):
    if window < 1:
        raise ValueError("window must be at least 1")
    seen = Counter()
    kept = [t for t in tokens if t in names]
    for i, a in enumerate(kept):
        for b in kept[i + 1:i + 1 + window]:
            if a != b or allow_same:
                seen[(a, b)] += 1
    web = {}
    for (a, b), n in seen.items():
        if n < min_count:
            continue
        back = seen.get((b, a), 0)
        strength = max(1, min(STRENGTH_MAX, int(log2(n)) + 1))
        lean = max(LEAN_MIN, min(LEAN_MAX, round(8 * (n - back) / (n + back)) - (1 if n < back else 0)))
        web[(a, b)] = [strength, lean]
    return web


_APOSTROPHES = str.maketrans({"\u2019": "'", "\u2018": "'", "\u02bc": "'"})


def words(text):
    """Lower-case words of a text (letters and apostrophes), the tokens the rest of this file counts. Typographic
    apostrophes count as plain ones: texts differ in which they use (many Gutenberg files are curly, others straight), and
    without this "don't" was one word in one file and "don" and "t" in another, which the contexts then learned as a
    difference between writers."""
    import re
    return re.findall(r"[a-z]+(?:'[a-z]+)?", text.lower().translate(_APOSTROPHES))


def load_vectors(path, words=None):
    """Read word vectors from a text file: one word per line followed by its numbers (GloVe, or word2vec's text
    form with its "count dim" first line); a .gz file is read as it is. With `words` only those are kept (the
    files hold hundreds of thousands). Returns {word: [floats]}."""
    import gzip
    opener = gzip.open if str(path).endswith(".gz") else open
    out, width = {}, None
    with opener(path, "rt", encoding="utf-8", errors="replace") as f:
        for line in f:
            parts = line.rstrip().split(" ")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                continue                                   # word2vec's header
            word = parts[0].lower()
            if (words is not None and word not in words) or word in out:
                continue
            try:
                vec = [float(x) for x in parts[1:]]
            except ValueError:
                continue
            if width is None:
                width = len(vec)
            if len(vec) == width:
                out[word] = vec
    if not out:
        raise ValueError(f"no word vectors found in {path}")
    return out


def _kmeans(points, width, k, iterations, seed):
    """Cluster unit-length sparse points ({word: [(index, value)]}) into k groups by cosine, k-means with the
    first k picks from a seeded sample. Uses numpy when it is installed (the same steps, much faster), else
    plain Python. Returns {word: cluster number}."""
    from math import sqrt
    from random import Random
    words = list(points)
    k = min(k, len(words))
    pick = Random(seed).sample(words, k)
    try:
        import numpy as np
    except ImportError:
        np = None
    if np is not None:
        X = np.zeros((len(words), width), dtype=np.float64)
        for r, w in enumerate(words):
            for key, v in points[w]:
                X[r, key] = v
        at = {w: r for r, w in enumerate(words)}
        C = X[[at[w] for w in pick]].copy()
        lab = None
        for _ in range(iterations):
            lab = np.concatenate([(X[a:a + 4096] @ C.T).argmax(axis=1) for a in range(0, len(words), 4096)])
            for j in range(k):
                member = X[lab == j]
                if len(member):
                    total = member.sum(axis=0)
                    norm = float(np.sqrt((total * total).sum()))
                    if norm:
                        C[j] = total / norm
        return {w: int(lab[r]) for r, w in enumerate(words)}
    centre = []
    for w in pick:
        c = [0.0] * width
        for key, v in points[w]:
            c[key] = v
        centre.append(c)
    label = {}
    for _ in range(iterations):
        label = {w: max(range(k), key=lambda j: sum(v * centre[j][key] for key, v in points[w])) for w in words}
        sums = [[0.0] * width for _ in range(k)]
        size = [0] * k
        for w, j in label.items():
            size[j] += 1
            for key, v in points[w]:
                sums[j][key] += v
        for j in range(k):
            norm = sqrt(sum(v * v for v in sums[j]))
            if size[j] and norm:
                centre[j] = [v / norm for v in sums[j]]
    return label


def concepts_from(tokens, own=100, clusters=98, vocab=4000, context=200, iterations=12, seed=0, vectors=None, limit=255):
    """Map a whole vocabulary onto at most `limit` concepts (255 by default: the table is 8 bits; examples/table_width.py
    tries wider tables, up to 65535 for 16 bits).

    The `own` commonest words are concepts of their own. The next words, down to the `vocab` commonest, are
    grouped into `clusters` concepts. Without `vectors` the grouping is by what stands just before and just
    after a word (the `context` commonest words as landmarks, square roots of the counts, cosine). With
    `vectors` ({word: [floats]}, from load_vectors, or an LLM's own token embeddings) it is by those vectors,
    so words that mean alike share a concept; a word with no vector goes to the catch-all. Every other word,
    and any word with no landmark beside it, goes to one catch-all concept "~other". A cluster is named "~"
    and its commonest word. Returns (names {concept: number}, aliases {word: concept}, other concept).
    Words that are concepts themselves are not in aliases."""
    from math import sqrt
    if own < 0 or clusters < 0 or own + clusters + 1 > limit:
        raise ValueError(f"own words, clusters and the catch-all concept must fit {limit} numbers")
    count = Counter(tokens)
    common = [t for t, _ in count.most_common(vocab)]
    own_words, rest = common[:own], common[own:]
    concepts = set(own_words)
    aliases = {}
    if rest and clusters:
        points = {}
        if vectors is None:
            landmark = {w: i for i, w in enumerate(common[:context])}
            width = 2 * context
            vec = {w: Counter() for w in rest}
            for p, q in zip(tokens, tokens[1:]):
                if p in vec and q in landmark:
                    vec[p][context + landmark[q]] += 1        # q follows p
                if q in vec and p in landmark:
                    vec[q][landmark[p]] += 1                  # p precedes q
            for w, c in vec.items():
                if c:
                    root = {k: sqrt(v) for k, v in c.items()}
                    norm = sqrt(sum(v * v for v in root.values()))
                    points[w] = [(k, v / norm) for k, v in root.items()]
        else:
            width = len(next(iter(vectors.values())))
            for w in rest:
                v = vectors.get(w)
                norm = sqrt(sum(x * x for x in v)) if v else 0.0
                if norm:
                    points[w] = [(i, x / norm) for i, x in enumerate(v)]
        words = [w for w in rest if w in points]
        if words:
            label = _kmeans(points, width, clusters, iterations, seed)
            head = {}
            for w in words:                                    # `words` is in order of commonness
                head.setdefault(label[w], w)
            for w in words:
                aliases[w] = "~" + head[label[w]]
            concepts |= set(aliases.values())
    other = "~other"                  # always: a token never seen in the text still has somewhere to go
    concepts.add(other)
    names = {c: i + 1 for i, c in enumerate(sorted(concepts))}
    return names, aliases, other


def concept_of(token, names, aliases, other):
    """The concept a token stands for: itself if it is one, its alias, else the catch-all (None if none)."""
    if token in names:
        return token
    return aliases.get(token, other)


def context_from(tokens, name, size=200, window=1, min_count=2, names=None, concepts=None, aliases=None, other=None):
    """An aether-context dict (vm/jobs.py) made from tokens: the commonest `size` words and their web.
    With `names` ({word: number}) that table is used as it is, so contexts can share one table.
    With `concepts` (a dict of concepts_from's options) the whole vocabulary is mapped onto concepts: the
    table holds concepts, and the file carries the word-to-concept aliases and the catch-all (version 2).
    With `names` and `aliases` (and `other`) from an existing context file, that mapping is used as it is, so
    several contexts can share one table and one mapping."""
    if concepts is not None or aliases or other:
        if concepts is not None:
            names, aliases, other = concepts_from(tokens, **concepts)
        aliases = aliases or {}
        mapped = [c for c in (concept_of(t, names, aliases, other) for t in tokens) if c]
        web = web_from(mapped, names, window, min_count)
        data = {"format": "aether-context", "version": 2, "name": name,
                "names": [[n, v] for n, v in sorted(names.items(), key=lambda kv: kv[1])],
                "web": [[a, b, s, l] for (a, b), (s, l) in sorted(web.items())]}
        if aliases:
            data["aliases"] = dict(sorted(aliases.items()))
        if other:
            data["other"] = other
        return data
    names = names_from(tokens, size) if names is None else names
    web = web_from(tokens, names, window, min_count)
    return {"format": "aether-context", "version": 1, "name": name,
            "names": [[n, v] for n, v in sorted(names.items(), key=lambda kv: kv[1])],
            "web": [[a, b, s, l] for (a, b), (s, l) in sorted(web.items())]}


def main():
    """python3 -m vm.ingest text.txt --name fiction --out fiction.json [--size 200] [--window 1]
    Makes a context file from a plain text file. Only counts are kept; none of the text is."""
    import argparse
    import json
    ap = argparse.ArgumentParser(description=main.__doc__)
    ap.add_argument("text")
    ap.add_argument("--name", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--size", type=int, default=200)
    ap.add_argument("--window", type=int, default=1)
    ap.add_argument("--min-count", type=int, default=2)
    args = ap.parse_args()
    with open(args.text, encoding="utf-8", errors="replace") as f:
        data = context_from(words(f.read()), args.name, args.size, args.window, args.min_count)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    print(f"{args.out}: {len(data['names'])} names, {len(data['web'])} links")


if __name__ == "__main__":
    main()
