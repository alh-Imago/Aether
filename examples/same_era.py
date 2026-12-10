"""Can it tell contemporaries apart?   python3 -m examples.same_era [VECTORS.gz]

Author and period are the same thing when the known authors are Defoe (about 1722), Dickens (1850) and Kipling (1900). Here two
more known authors are added whose period overlaps: Chesterton (1908: three books, same years as Kipling's later work) and Austen
(1811-17: three novels, between Defoe and Dickens). Five contexts, one book held out at a time (38 books: the 32 of
examples/lobo_test plus the six new ones; books that share passages are left out together as before). Offsets are cross-fitted
as in lobo_test. Reported: share of streams right for the five-way choice, the confusion between authors, and for comparison
the same books under the original three-way choice (Chesterton and Austen streams cannot be right there, so only Kipling,
Dickens and Defoe books are compared).
LENS=600,1500  PER=40
"""
import glob
import os
import random
import sys
from collections import Counter, defaultdict
from statistics import mean

from examples.lobo_test import ALL, BOOKS, U, body, usable
from vm.ingest import concepts_from, concept_of, load_vectors, web_from, words
from vm.scoring import web_score, web_total

NLTK = "/tmp/nltk/gutenberg/"
EXTRA = {"Emma": ("Austen", "austen-emma"), "Persuasion": ("Austen", "austen-persuasion"),
         "Sense and Sensibility": ("Austen", "austen-sense"), "The Ball and the Cross": ("Chesterton", "chesterton-ball"),
         "Father Brown": ("Chesterton", "chesterton-brown"), "The Man Who Was Thursday": ("Chesterton", "chesterton-thursday")}
AUTHS = ("Kipling", "Dickens", "Defoe", "Austen", "Chesterton")
THREE = AUTHS[:3]


def main(vector_file=None):
    lens = [int(x) for x in os.environ.get("LENS", "600,1500").split(",")]
    per = int(os.environ.get("PER", 40))
    text = {n: body(glob.glob(U + "*" + p[2] + "*")[0]) for n, p in ALL.items()}
    author = {n: p[0] for n, p in ALL.items()}
    for n, (a, f) in EXTRA.items():
        text[n] = words(open(NLTK + f + ".txt", errors="replace").read())
        author[n] = a
    test_books = [n for n in text if n in BOOKS or n in EXTRA]
    allwords = [w for t in text.values() for w in t]
    vec = load_vectors(vector_file, set(allwords)) if vector_file else None
    names, aliases, other = concepts_from(allwords, vectors=vec)
    cmap = lambda ts: [concept_of(t, names, aliases, other) for t in ts]
    mapped = {n: cmap(ts) for n, ts in text.items()}
    related = lambda n, held: n == held or not usable(n, held) if n in ALL and held in ALL else n == held
    rng = random.Random(11)
    streams = {(n, L): [sorted({(a, b) for a, b in zip(m, m[1:]) if a != b}) for m in
                        (mapped[n][s:s + L] for s in (rng.randrange(len(text[n]) - L) for _ in range(per)))]
               for n in test_books for L in lens}
    cache = {}

    def web(a, held):
        left = tuple(sorted(n for n in text if author[n] == a and not related(n, held)))
        if (a, left) not in cache:
            w = web_from([t for n in left for t in mapped[n]], names, 1, 2)
            cache[(a, left)] = (w, web_total(w))
        return cache[(a, left)]

    raw = {}
    for i, held in enumerate(test_books):
        webs = {a: web(a, held) for a in AUTHS}
        for L in lens:
            raw[(held, L)] = [{a: web_score(webs[a][0], p, len(names), total=webs[a][1]) for a in AUTHS}
                              for p in streams[(held, L)]]
        print(f"fold {i + 1}/{len(test_books)} {held}", flush=True)
    print(f"\ntable: {'vectors' if vec else 'neighbours'}; {len(test_books)} books held out in turn, {per} streams each")
    for L in lens:
        def offsets(held, auths):
            pc = defaultdict(lambda: defaultdict(list))
            for ob in test_books:
                if ob != held:
                    for sc in raw[(ob, L)]:
                        mu = mean(sc[a] for a in auths)
                        for a in auths:
                            pc[author[ob]][a].append(sc[a] - mu)
            return {a: mean(mean(pc[k][a]) for k in auths) for a in auths}
        for label, auths in (("five authors", AUTHS), ("three authors", THREE)):
            conf = defaultdict(Counter)
            per_book = {}
            for held in test_books:
                if label == "three authors" and author[held] not in THREE:
                    continue
                off = offsets(held, auths)
                picks = [max(auths, key=lambda a: sc[a] - off[a]) for sc in raw[(held, L)]]
                conf[author[held]].update(picks)
                per_book[held] = mean(p == author[held] for p in picks)
            print(f"\n--- {L}-word streams, {label} (rows: true author; columns: chosen) ---")
            print(f"{'':11}" + "".join(f"{a:>11}" for a in auths) + "   right")
            for t in auths:
                if conf[t]:
                    n = sum(conf[t].values())
                    print(f"{t:11}" + "".join(f"{conf[t][a] / n:11.0%}" for a in auths) + f"   {conf[t][t] / n:.0%}")
            if label == "five authors":
                print("per book: " + "; ".join(f"{b} {r:.0%}" for b, r in per_book.items() if b in EXTRA))
                five = per_book
            else:
                same = [b for b in per_book]
                print(f"Kipling, Dickens, Defoe books: {mean(per_book[b] for b in same):.0%} with three authors, "
                      f"{mean(five[b] for b in same):.0%} with five (adding Austen and Chesterton)")


    strangers_check(text, author, mapped, names, aliases, other, cmap, test_books, raw, lens, web)


def strangers_check(text, author, mapped, names, aliases, other, cmap, test_books, raw, lens, web):
    """Format control. Austen and Chesterton come from the NLTK copies of the texts, the three older authors from other
    Gutenberg files, so a difference in how the files were prepared could be mistaken for a difference between writers. If so,
    other NLTK texts (not by Austen or Chesterton) would go to Austen and Chesterton far more than texts from the other
    source do. All contexts here are built from every book of the author (nothing held out); the strangers are the other
    sources used elsewhere in this folder. Offsets are the average of the leave-one-book-out offsets."""
    import glob as _glob
    from examples.lobo_calibrate import B14, NLTK_FILES
    from examples.score_dump import ERA_FILES
    L = max(lens)
    lines = open(_glob.glob(U + "15304a71*")[0], errors="replace").read().split("\n")
    srcs = [(w, words(" ".join(lines[a - 1:b])), "other") for w, (a, b) in B14.items()]
    srcs += [("Aguilar 1", body(_glob.glob(U + "6598e24c*")[0]), "other"), ("Aguilar 2", body(_glob.glob(U + "86233d93*")[0]), "other"),
             ("Wonders anthology", body(_glob.glob(U + "9237bbce*")[0]), "other"), ("J. L. Kipling", body(_glob.glob(U + "ea9f1f13*")[0]), "other")]
    for f in NLTK_FILES + ERA_FILES:
        if not f.startswith(("austen", "chesterton")):
            srcs.append((f, words(open(NLTK + f + ".txt", errors="replace").read())[:40000], "NLTK"))
    pc = defaultdict(lambda: defaultdict(list))
    off_all = []
    for held in test_books:
        pc = defaultdict(lambda: defaultdict(list))
        for ob in test_books:
            if ob != held:
                for sc in raw[(ob, L)]:
                    mu = mean(sc[a] for a in AUTHS)
                    for a in AUTHS:
                        pc[author[ob]][a].append(sc[a] - mu)
        off_all.append({a: mean(mean(pc[k][a]) for k in AUTHS) for a in AUTHS})
    off = {a: mean(o[a] for o in off_all) for a in AUTHS}
    full = {a: web(a, "<none>") for a in AUTHS}
    rng = random.Random(5)
    print(f"\n--- strangers against the five full contexts, {L}-word streams, 30 per source (share chosen) ---")
    print(f"{'source':22}{'file':>6}" + "".join(f"{a:>11}" for a in AUTHS))
    tally = defaultdict(list)
    for name, t, kind in srcs:
        picks = Counter()
        for _ in range(30):
            s = rng.randrange(len(t) - L)
            m = cmap(t[s:s + L])
            pairs = sorted({(a, b) for a, b in zip(m, m[1:]) if a != b})
            sc = {a: web_score(full[a][0], pairs, len(names), total=full[a][1]) for a in AUTHS}
            picks[max(AUTHS, key=lambda a: sc[a] - off[a])] += 1
        print(f"{name:22}{kind:>6}" + "".join(f"{picks[a] / 30:11.0%}" for a in AUTHS))
        tally[kind].append(picks["Austen"] / 30 + picks["Chesterton"] / 30)
    for kind, v in tally.items():
        print(f"share going to Austen or Chesterton, {kind} sources ({len(v)}): {mean(v):.0%}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
