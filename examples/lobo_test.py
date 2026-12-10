"""Leave one book out.   python3 -m examples.lobo_test [VECTORS.gz]   (no vectors: neighbour-count clusters)

21 books by three authors. For each book in turn the author's context is built from the author's OTHER books (the other
authors' contexts use all their books) and streams cut at random from the held-out book are matched against the three.
Offsets are cross-fitted: the offsets used for a held-out book come from the streams of the OTHER held-out books, so no
stream sets its own offsets. The concept table is built from all the text (vocabulary only; a small leak, not corrected).
Gutenberg licence text is stripped. LENS=200,600,1500  PER=60 streams per book.
"""
import glob
import os
import random
import sys
from collections import defaultdict
from statistics import mean

from vm.ingest import concepts_from, concept_of, load_vectors, web_from, words
from vm.scoring import web_score

U = "/mnt/user-data/uploads/"
BOOKS = {  # name: (author, genre, file prefix)
    "Jungle Book": ("Kipling", "stories", "4d7c7455"), "Just So": ("Kipling", "stories", "19996278"),
    "Puck": ("Kipling", "stories", "8b629d7b"), "Kim": ("Kipling", "novel", "8efbd340"),
    "Day's Work": ("Kipling", "stories", "5f91cdde"), "From Sea to Sea": ("Kipling", "travel", "da32b47f"),
    "Verses": ("Kipling", "poetry", "dbd82ffc"),
    "Copperfield": ("Dickens", "novel", "9e66bdc5"), "Great Expectations": ("Dickens", "novel", "acc1818e"),
    "Christmas Carol": ("Dickens", "stories", "15e2b087"), "Drood": ("Dickens", "novel", "757c66db"),
    "Two Cities": ("Dickens", "novel", "a3ab8920"), "Nickleby": ("Dickens", "novel", "1b665c44"),
    "American Notes": ("Dickens", "travel", "4ae1335e"), "Reprinted Pieces": ("Dickens", "essays", "ba2cc8f3"),
    "Crusoe": ("Defoe", "novel", "9cf9d055"), "Moll Flanders": ("Defoe", "novel", "c0b9161e"),
    "History of the Devil": ("Defoe", "essays", "047c0960"), "Sheppard": ("Defoe", "stories", "fa609737"),
    "Atalantis Major": ("Defoe", "essays", "77159bee"), "Dickory Cronke": ("Defoe", "stories", "8cec2cc6"),
}
AUTHORS = ("Kipling", "Dickens", "Defoe")


def body(path):
    t = open(path, errors="replace").read()
    a = t.find("*** START OF")
    b = t.find("*** END OF")
    if a >= 0:
        t = t[t.index("\n", a):b if b > a else len(t)]
    return words(t)


def main(vector_file=None):
    lens = [int(x) for x in os.environ.get("LENS", "200,600,1500").split(",")]
    per = int(os.environ.get("PER", 60))
    text = {n: body(glob.glob(U + "*" + p[2] + "*")[0]) for n, p in BOOKS.items()}
    allwords = [w for t in text.values() for w in t]
    vec = load_vectors(vector_file, set(allwords)) if vector_file else None
    names, aliases, other = concepts_from(allwords, vectors=vec)
    mapped = {n: [concept_of(t, names, aliases, other) for t in ts] for n, ts in text.items()}
    print(f"{sum(map(len, text.values()))} words in {len(text)} books; table: {'vectors' if vec else 'neighbours'}")
    rng = random.Random(11)
    streams = {(n, L): [text[n][s:s + L] for s in (rng.randrange(len(text[n]) - L) for _ in range(per))]
               for n in BOOKS for L in lens}
    raw = {}                                   # (book, length) -> list of {author: score}
    for held in BOOKS:
        webs = {}
        for a in AUTHORS:
            toks = [t for n, ts in mapped.items() if BOOKS[n][0] == a and n != held for t in ts]
            webs[a] = web_from(toks, names, 1, 2)
        for L in lens:
            out = []
            for s in streams[(held, L)]:
                m = [concept_of(t, names, aliases, other) for t in s]
                pairs = sorted({(a, b) for a, b in zip(m, m[1:]) if a != b})
                out.append({a: web_score({k: list(v) for k, v in webs[a].items()}, pairs, len(names)) for a in AUTHORS})
            raw[(held, L)] = out
    for L in lens:
        res = defaultdict(list)
        for held in BOOKS:
            true = BOOKS[held][0]
            # offsets for this fold: per other true class, mean over that class's OTHER books of (score - row mean);
            # then averaged over classes (the true class of the held-out book is represented by its other books)
            per_class = defaultdict(lambda: defaultdict(list))
            for other_book in BOOKS:
                if other_book == held:
                    continue
                for sc in raw[(other_book, L)]:
                    mu = mean(sc.values())
                    for a in AUTHORS:
                        per_class[BOOKS[other_book][0]][a].append(sc[a] - mu)
            off = {a: mean(mean(per_class[k][a]) for k in AUTHORS) for a in AUTHORS}
            right_raw = sum(max(sc, key=sc.get) == true for sc in raw[(held, L)])
            right = sum(max(sc, key=lambda a: sc[a] - off[a]) == true for sc in raw[(held, L)])
            res[held] = (right_raw, right, len(raw[(held, L)]))
        print(f"\n--- streams of {L} words, {per} per book (right of {per}: raw / with offsets) ---")
        by_author, by_genre = defaultdict(list), defaultdict(list)
        for author in AUTHORS:
            line = []
            for n, (a, g, _) in BOOKS.items():
                if a == author:
                    r0, r1, k = res[n]
                    line.append(f"{n} {r0}/{r1}")
                    by_author[a].append(r1 / k); by_genre[g].append(r1 / k)
            print(f"{author}: " + "; ".join(line))
        print("mean share right with offsets, by author: " + ", ".join(f"{a} {mean(v):.0%}" for a, v in by_author.items())
              + " | by genre: " + ", ".join(f"{g} {mean(v):.0%}" for g, v in sorted(by_genre.items()))
              + f" | all books {mean(x for v in by_author.values() for x in v):.0%}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
