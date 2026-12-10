"""Ten authors instead of three.   python3 -m examples.many_authors VECTORS.gz OUT.txt

The leave-one-book-out test of examples/lobo_test.py with seven more known authors: Twain, Stevenson, Swift, Fielding, Conan
Doyle, Austen and Chesterton, beside Kipling, Dickens and Defoe. The new books are in a folder given by NEWBOOKS (default
/tmp/b45: "Book 45.txt" ... "Book 68.txt", Gutenberg files), Austen's three older books and Chesterton's three come from the NLTK
Gutenberg copies. Book 50 (a list of timestamps), Book 64 (98% of it is inside Book 61) and Books 72, 73, 78, 80, 81, 82 (copies of 51, 55, 63, Irish Guards, American Notes and Reprinted Pieces) are left out.
Each fold holds one book out, builds all ten contexts from the other books (books that share passages with it are left out
too), and scores 60 streams cut from the held-out book against all ten. Offsets are cross-fitted from the other held-out
books as before. CONFIG=8bit (the 199-concept table) or 13bit (500 own + 6000 clusters, smoothing fixed as at 200 concepts).
CAP=0 trains each author on everything usable; CAP=100000 on 100,000 words each (random 2,000-word pieces, 2 draws).
"""
import glob
import os
import random
import re
import sys
import zlib
from collections import Counter, defaultdict
from statistics import mean

from examples.lobo_test import ALL as OLD_ALL, BOOKS as OLD_BOOKS, OVERLAP, U, body
from examples.scale_tests import CHUNK, pairs_count, web_of
from vm.ingest import concepts_from, concept_of, load_vectors, words
from vm.scoring import web_score, web_total

NEW = os.environ.get("NEWBOOKS", "/tmp/b45/")
NLTK = "/tmp/nltk/gutenberg/"
# name: (author, genre, source)   source: ("new", number) or ("nltk", file)
NEWBOOK = {
    "Tom Sawyer": ("Twain", "novel", 45), "Huckleberry Finn": ("Twain", "novel", 46), "Connecticut Yankee": ("Twain", "novel", 47),
    "What Is Man": ("Twain", "essays", 48), "Twain Speeches": ("Twain", "speeches", 49), "Europe and Elsewhere": ("Twain", "essays", 51), "Tramp Abroad": ("Twain", "travel", 71),
    "Jekyll and Hyde": ("Stevenson", "novel", 52), "Treasure Island": ("Stevenson", "novel", 53),
    "Virginibus Puerisque": ("Stevenson", "essays", 54), "Across the Plains": ("Stevenson", "essays", 55), "In the South Seas": ("Stevenson", "travel", 74),
    "Kidnapped": ("Stevenson", "novel", 75), "Catriona": ("Stevenson", "novel", 76), "Travels with a Donkey": ("Stevenson", "travel", 77),
    "Gulliver": ("Swift", "novel", 56), "Drapier Letters": ("Swift", "essays", 57), "Tale of a Tub": ("Swift", "essays", 69),
    "Journey to the Next World": ("Fielding", "stories", 58), "Fielding Works 12": ("Fielding", "plays", 59), "Joseph Andrews": ("Fielding", "novel", 70),
    "Adventures of Sherlock Holmes": ("Doyle", "stories", 60), "Memoirs of Sherlock Holmes": ("Doyle", "stories", 61),
    "Hound of the Baskervilles": ("Doyle", "novel", 62), "Great Boer War": ("Doyle", "history", 63), "Lost World": ("Doyle", "novel", 65), "Memories and Adventures": ("Doyle", "memoir", 79),
    "Pride and Prejudice": ("Austen", "novel", 66), "Mansfield Park": ("Austen", "novel", 67), "Northanger Abbey": ("Austen", "novel", 68),
}
NLTKBOOK = {
    "Emma": ("Austen", "novel", "austen-emma"), "Persuasion": ("Austen", "novel", "austen-persuasion"),
    "Sense and Sensibility": ("Austen", "novel", "austen-sense"),
    "Ball and the Cross": ("Chesterton", "novel", "chesterton-ball"), "Father Brown": ("Chesterton", "stories", "chesterton-brown"),
    "Thursday": ("Chesterton", "novel", "chesterton-thursday"),
}
# Taken out of the library on 10 Dec 2026 (kept here so the decision can be reversed; findings.md says why):
REMOVED = {
    "Childs History of England": ("Dickens", "history", 83),   # recognised 5% of the time; cost the other Dickens books 7 points
    "Humble Proposal": ("Defoe", "essays", 84),                 # 14,000 words; Defoe +2 points, within noise
    "Seasonable Warning": ("Defoe", "essays", 85),              # 6,000 words; same
}
AUTHORS = ("Kipling", "Dickens", "Defoe", "Twain", "Stevenson", "Swift", "Fielding", "Doyle", "Austen", "Chesterton")
ORIGINAL = ("Kipling", "Dickens", "Defoe")


def read_text(src):
    kind, ref = src
    if kind == "new":
        t = open(f"{NEW}Book {ref}.txt", errors="replace").read()
        a, b = t.find("*** START OF"), t.find("*** END OF")
        if a >= 0:
            t = t[t.index("\n", a):b if b > a else len(t)]
        return words(t)
    return words(open(NLTK + ref + ".txt", errors="replace").read())


def registry():
    reg = {}
    for n, (a, g, p) in OLD_ALL.items():
        reg[n] = (a, g, ("old", p))
    for n, (a, g, k) in NEWBOOK.items():
        reg[n] = (a, g, ("new", k))
    for n, (a, g, k) in NLTKBOOK.items():
        reg[n] = (a, g, ("nltk", k))
    return reg


def evaluate(raw, tested, L):
    """Share right per tested book with cross-fitted class-balanced offsets, and the confusion counts."""
    right, conf = {}, {}
    for held in tested:
        true = REG[held][0]
        per_class = defaultdict(lambda: defaultdict(list))
        for other in tested:
            if other == held:
                continue
            for sc in raw[(other, L)]:
                mu = mean(sc.values())
                for a in AUTHORS:
                    per_class[REG[other][0]][a].append(sc[a] - mu)
        off = {a: mean(mean(per_class[k][a]) for k in AUTHORS if per_class[k][a]) for a in AUTHORS}
        got = Counter(max(sc, key=lambda a: sc[a] - off[a]) for sc in raw[(held, L)])
        conf[held] = got
        right[held] = got[true] / len(raw[(held, L)])
    return right, conf


REG = registry()


def main(vector_file, out):
    lens = [int(x) for x in os.environ.get("LENS", "600,1500").split(",")]
    per = int(os.environ.get("PER", 60))
    cap = int(os.environ.get("CAP", 0))
    config = os.environ.get("CONFIG", "8bit")
    text = {}
    for n, (a, g, src) in REG.items():
        text[n] = body(glob.glob(U + "*" + src[1] + "*")[0]) if src[0] == "old" else read_text(src)
    tested = [n for n in REG if (n in OLD_BOOKS) or (n in NEWBOOK) or (n in NLTKBOOK)]
    tested = [n for n in tested if len(text[n]) >= 20000 and n not in os.environ.get("TRAINONLY", "").split(";")]
    allwords = [w for t in text.values() for w in t]
    vec = load_vectors(vector_file, set(allwords))
    opts = {"own": 500, "clusters": 6000, "vocab": 40000} if config == "13bit" else {}
    names, aliases, other = concepts_from(allwords, vectors=vec, limit=65535, **opts)
    smooth_vocab = 200 if config == "13bit" else len(names)
    mapped = {n: [concept_of(t, names, aliases, other) for t in ts] for n, ts in text.items()}
    chunks = {n: [pairs_count(ts[i:i + CHUNK]) for i in range(0, len(ts), CHUNK)] for n, ts in mapped.items()}
    whole = {n: sum((c for c in cs), Counter()) for n, cs in chunks.items()}
    rng = random.Random(11)
    pos = {(n, L): [(s, s + L) for s in (rng.randrange(len(text[n]) - L) for _ in range(per))] for n in tested for L in lens}
    qs = {k: [sorted(pairs_count(mapped[k[0]][a:b])) for a, b in v] for k, v in pos.items()}
    ok = lambda n, held: n != held and frozenset((n, held)) not in OVERLAP
    f = open(out, "w")

    def say(s=""):
        print(s, flush=True)
        f.write(s + "\n")
    total = Counter()
    for n in text:
        total[REG[n][0]] += len(text[n])
    say(f"{len(AUTHORS)} authors, {len(tested)} tested books, table {config} = {len(names)} concepts, "
        f"{'all usable text' if not cap else f'{cap:,} words per author'}")
    say("words per author: " + ", ".join(f"{a} {total[a]:,}" for a in AUTHORS))
    reps = 2 if cap else 1
    results = {L: [] for L in lens}
    confs = {L: [] for L in lens}
    for rep in range(reps):
        raw = {}
        for held in tested:
            webs, tot = {}, {}
            for a in AUTHORS:
                pool = [n for n in text if REG[n][0] == a and ok(n, held)]
                if cap:
                    cp = [(n, i) for n in pool for i in range(len(chunks[n]))]
                    random.Random(1000 * rep + zlib.crc32(held.encode()) % 997 + AUTHORS.index(a)).shuffle(cp)
                    seen = Counter()
                    for n, i in cp[:cap // CHUNK]:
                        seen.update(chunks[n][i])
                else:
                    seen = Counter()
                    for n in pool:
                        seen.update(whole[n])
                webs[a] = web_of(seen, 2)
                tot[a] = web_total(webs[a])
            for L in lens:
                raw[(held, L)] = [{a: web_score(webs[a], p, smooth_vocab, total=tot[a]) for a in AUTHORS} for p in qs[(held, L)]]
        for L in lens:
            r, c = evaluate(raw, tested, L)
            results[L].append(r)
            confs[L].append(c)
    for L in lens:
        right = {n: mean(r[n] for r in results[L]) for n in tested}
        by = defaultdict(list)
        for n in tested:
            by[REG[n][0]].append(right[n])
        allr = mean(x for v in by.values() for x in v)
        orig = mean(x for a in ORIGINAL for x in by[a])
        say(f"\n--- {L}-word streams: all books {allr:.1%} (the 32 Kipling/Dickens/Defoe books alone: {orig:.1%}) ---")
        say("by author: " + ", ".join(f"{a} {mean(by[a]):.0%} ({len(by[a])} books)" for a in AUTHORS if by[a]))
        agg = defaultdict(Counter)
        for c in confs[L]:
            for n in tested:
                agg[REG[n][0]].update(c[n])
        say("where each author's streams went (wrong ones, % of that author's streams):")
        for a in AUTHORS:
            tot_a = sum(agg[a].values())
            wrong = ", ".join(f"{b} {agg[a][b] / tot_a:.0%}" for b, _ in agg[a].most_common() if b != a and agg[a][b] / tot_a >= 0.02)
            say(f"   {a:11s} {agg[a][a] / tot_a:4.0%} right; wrong to: {wrong or '-'}")
        def wrong_to(n):
            c = Counter()
            for cc in confs[L]:
                c.update(cc[n])
            t = sum(c.values())
            return ", ".join(f"{a} {k / t:.0%}" for a, k in c.most_common() if a != REG[n][0] and k / t >= 0.1)
        weak = [f"{n} {right[n]:.0%} -> {wrong_to(n)}" for n in tested if right[n] < 0.7]
        say("books under 70% (where the wrong streams went): " + ("; ".join(weak) or "none"))
        by_genre = defaultdict(list)
        for n in tested:
            by_genre[REG[n][1]].append(right[n])
        say("by kind: " + ", ".join(f"{g} {mean(v):.0%}" for g, v in sorted(by_genre.items())))
    f.close()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
