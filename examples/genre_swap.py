"""Does the kind of training text matter?   python3 -m examples.genre_swap [VECTORS.gz]

Non-fiction = travel, essays and history: From Sea to Sea, Kipling's American Notes, Letters of Marque, Letters of Travel, Irish
Guards, Independence; Dickens's American Notes, Reprinted Pieces, Pictures from Italy, Uncommercial Traveller; History of the
Devil, Atalantis Major, Sheppard (the semi-factual one). Fiction = the other novels and story books (Kipling's Verses, poetry, is left out of both).
Each author's training text is capped at CAP words (default 160,000, evenly spread blocks), in every regime, so only the KIND
of text differs. Regimes: train on fiction -> test on non-fiction; non-fiction -> fiction; fiction -> fiction and
non-fiction -> non-fiction (each held-out book left out of its author's training). Share of 60 streams right per book,
raw and with cross-fitted offsets (offsets from the OTHER test books' streams), averaged over books.
LENS=600,1500  PER=60  CAP=160000
"""
import glob
import os
import random
import sys
from collections import defaultdict
from statistics import mean

from examples.lobo_test import ALL, AUTHORS, BOOKS, U, body, usable
from vm.ingest import concepts_from, concept_of, load_vectors, web_from
from vm.scoring import web_score, web_total

NONFIC = {"From Sea to Sea", "American Notes", "Reprinted Pieces", "History of the Devil", "Atalantis Major", "Sheppard",
          "Kipling American Notes", "Letters of Marque", "Letters of Travel", "Irish Guards", "Independence",
          "Pictures from Italy", "Uncommercial Traveller"}
FIC = {n for n in ALL if n not in NONFIC and n != "Verses"}


def spread(books, cap, rng):
    """About `cap` words from the books, taken as blocks of 1000 spread over every book in proportion to its size."""
    total = sum(len(t) for t in books.values())
    out = []
    for n, t in books.items():
        want = min(len(t), int(cap * len(t) / total)) if total > cap else len(t)
        blocks = max(1, want // 1000)
        starts = sorted(rng.sample(range(0, max(1, len(t) - 1000), 1000), min(blocks, max(1, (len(t) - 1000) // 1000))))
        for s in starts:
            out.extend(t[s:s + 1000])
    return out


def main(vector_file=None):
    lens = [int(x) for x in os.environ.get("LENS", "600,1500").split(",")]
    per, cap = int(os.environ.get("PER", 60)), int(os.environ.get("CAP", 160000))
    text = {n: body(glob.glob(U + "*" + p[2] + "*")[0]) for n, p in ALL.items()}
    allwords = [w for t in text.values() for w in t]
    vec = load_vectors(vector_file, set(allwords)) if vector_file else None
    names, aliases, other = concepts_from(allwords, vectors=vec)
    cmap = lambda ts: [concept_of(t, names, aliases, other) for t in ts]
    mapped = {n: cmap(ts) for n, ts in text.items()}
    rng = random.Random(3)
    streams = {(n, L): [sorted({(a, b) for a, b in zip(m, m[1:]) if a != b}) for m in
                        (cmap(text[n][s:s + L]) for s in (rng.randrange(len(text[n]) - L) for _ in range(per)))]
               for n in BOOKS for L in lens}
    print(f"table: {'vectors' if vec else 'neighbours'}; training capped at {cap} words per author; "
          f"fiction books {len(FIC)}, non-fiction books {len(NONFIC)}")
    for kind, ss in (("fiction", FIC), ("non-fiction", NONFIC)):
        print(f"  {kind} words available per author: " + ", ".join(
            f"{a} {sum(len(text[n]) for n in ss if ALL[n][0] == a):,}" for a in AUTHORS))

    def contexts(train_set, held=None):
        webs = {}
        for a in AUTHORS:
            pool = {n: mapped[n] for n in train_set if ALL[n][0] == a and usable(n, held)}
            if not pool:
                return None
            toks = spread(pool, cap, random.Random(hash((a, held)) & 0xFFFF))
            w = web_from(toks, names, 1, 2)
            webs[a] = (w, web_total(w))
        return webs

    def scores(webs, pairs):
        return {a: web_score(w, pairs, len(names), total=t) for a, (w, t) in webs.items()}

    def regime(train_set, test_set, leave_out):
        raw = {}
        shared = None if leave_out else contexts(train_set)
        for held in sorted(b for b in test_set if b in BOOKS):
            webs = contexts(train_set, held) if leave_out else shared
            if webs is None:
                continue                      # an author with no other book of this kind
            for L in lens:
                raw[(held, L)] = [scores(webs, p) for p in streams[(held, L)]]
        return raw

    def summarise(label, raw):
        books = sorted({b for b, _ in raw})
        for L in lens:
            res = {}
            for held in books:
                per_class = defaultdict(lambda: defaultdict(list))
                for ob in books:
                    if ob != held:
                        for sc in raw[(ob, L)]:
                            mu = mean(sc.values())
                            for a in AUTHORS:
                                per_class[BOOKS[ob][0]][a].append(sc[a] - mu)
                off = {a: mean(mean(per_class[k][a]) for k in per_class) for a in AUTHORS}
                true = BOOKS[held][0]
                res[held] = (mean(max(sc, key=sc.get) == true for sc in raw[(held, L)]),
                             mean(max(sc, key=lambda a: sc[a] - off[a]) == true for sc in raw[(held, L)]))
            by = defaultdict(list)
            for held, (r0, r1) in res.items():
                by[BOOKS[held][0]].append(r1)
            print(f"{label:34} {L:5} words: {len(res)} books; right raw {mean(r for r, _ in res.values()):.0%}, with offsets "
                  f"{mean(r for _, r in res.values()):.0%}  (by author: " + ", ".join(f"{a} {mean(v):.0%}" for a, v in by.items()) + ")")
            if label.startswith("fiction -> non") or label.startswith("non-fiction -> non"):
                print("      per book: " + "; ".join(f"{b} {r1:.0%}" for b, (_, r1) in res.items()))

    summarise("fiction -> non-fiction", regime(FIC, NONFIC, False))
    summarise("non-fiction -> fiction", regime(NONFIC, FIC, False))
    summarise("fiction -> fiction (leave one out)", regime(FIC, FIC, True))
    summarise("non-fiction -> non-fiction (l.o.o.)", regime(NONFIC, NONFIC, True))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
