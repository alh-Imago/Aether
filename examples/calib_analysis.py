"""Analyses on saved leave-one-book-out scores.   python3 -m examples.calib_analysis SCORES.pkl

SCORES.pkl comes from examples/score_dump.py. Two parts:

1. Weighted calibration. The clear-best margin is the lowest lead (best minus second, after offsets) at which 90% of the
   streams called are right, counting a stranger as wrong. The calibration strangers were 1 in 5.6 of the rows, so here each
   stranger row counts WEIGHTS times (0 = known streams only). Tested on the held-out book's streams and on the other half
   of the stranger sources. Reported: share of known streams called, share of those right, share of strangers claimed, and the
   share of calls that are right if known streams and strangers arrived 1:1 and 1:5.
2. Era. The three authors write in three different periods (Defoe about 1722, Dickens about 1850, Kipling about 1900), so
   with these three alone author and period are the same thing. The strangers (and eleven more dated texts) span 1599 to 1915:
   which author do they go to, and does it follow the period? Years are approximate: the year of the work where it is one work,
   otherwise the middle of the writer's main period.
"""
import pickle
import random
import sys
from collections import Counter, defaultdict
from statistics import mean

WEIGHTS = (0, 1, 3, 6, 12, 24)
AUTH_YEAR = {"Defoe": 1722, "Dickens": 1850, "Kipling": 1900}
YEAR = {"Hogg": 1825, "Irving": 1825, "Hawthorne": 1845, "Poe": 1845, "Brown": 1800, "Stockton": 1885, "Twain": 1885,
        "Harte": 1875, "Hardy": 1890, "James": 1895, "Stevenson": 1885, "Aguilar 1": 1845, "Aguilar 2": 1845,
        "austen-emma": 1815, "austen-persuasion": 1817, "austen-sense": 1811, "edgeworth-parents": 1800,
        "melville-moby_dick": 1851, "carroll-alice": 1865, "bryant-stories": 1907, "burgess-busterbrown": 1915,
        "chesterton-ball": 1909, "chesterton-brown": 1911, "chesterton-thursday": 1908, "J. L. Kipling": 1891,
        "bible-kjv": 1611, "blake-poems": 1794, "milton-paradise": 1667, "shakespeare-caesar": 1599,
        "shakespeare-hamlet": 1601, "shakespeare-macbeth": 1606, "whitman-leaves": 1855}
BOOK_YEAR = {"Jungle Book": 1894, "Just So": 1902, "Puck": 1906, "Kim": 1901, "Day's Work": 1898, "From Sea to Sea": 1899,
             "Verses": 1900, "Captains Courageous": 1897, "Life's Handicap": 1891, "Kipling Reader": 1900,
             "Letters of Travel": 1920, "Letters of Marque": 1891, "Kipling American Notes": 1891, "Irish Guards": 1923,
             "Copperfield": 1850, "Great Expectations": 1861, "Christmas Carol": 1843, "Drood": 1870, "Two Cities": 1859,
             "Nickleby": 1839, "American Notes": 1842, "Reprinted Pieces": 1858, "Pictures from Italy": 1846,
             "Uncommercial Traveller": 1860, "Battle of Life": 1846, "Perils of English Prisoners": 1857,
             "Crusoe": 1719, "Moll Flanders": 1722, "History of the Devil": 1726, "Sheppard": 1724, "Atalantis Major": 1711,
             "Dickory Cronke": 1719}


def margin_w(known_rows, strange_rows, w, target=0.9, min_called=5):
    rows = [(l, ok, 1.0) for l, ok in known_rows] + ([(l, False, float(w)) for l, _ in strange_rows] if w else [])
    rows.sort(key=lambda r: -r[0])
    found, right, called, n = None, 0.0, 0.0, 0
    for i, (lead, ok, wt) in enumerate(rows):
        right += wt * ok
        called += wt
        n += 1
        if not (i + 1 < len(rows) and rows[i + 1][0] == lead) and n >= min_called and right / called >= target:
            found = lead
    return found


def fold_offsets(own, books, author, held, L):
    per_class = defaultdict(lambda: defaultdict(list))
    for ob in books:
        if ob != held:
            for sc in own[(ob, L)]:
                mu = mean(sc.values())
                for a in AUTH_YEAR:
                    per_class[author[ob]][a].append(sc[a] - mu)
    return {a: mean(mean(per_class[k][a]) for k in AUTH_YEAR) for a in AUTH_YEAR}


def lead_of(sc, off):
    v = sorted(((x - off[c], c) for c, x in sc.items()), reverse=True)
    return v[0][0] - v[1][0], v[0][1]


def spearman(xs, ys):
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r
    rx, ry = ranks(xs), ranks(ys)
    mx, my = mean(rx), mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5
    return num / den if den else 0.0


def main(path):
    d = pickle.load(open(path, "rb"))
    own, fold, group, author = d["own"], d["fold"], d["groups"], d["author"]
    books = list(author)
    srcs = [n for n in group]
    print(f"table: {d['table']}; {len(books)} books; strangers: {sum(g == 'cal' for g in group.values())} calibrate, "
          f"{sum(g == 'test' for g in group.values())} test, {sum(g == 'era' for g in group.values())} era-only")
    for L in d["lens"]:
        # ---- 1. weighted calibration
        agg = {w: defaultdict(float) for w in WEIGHTS}
        per_src = {w: Counter() for w in WEIGHTS}
        n_known = n_str = 0
        src_n = Counter()
        era_top, era_claim = defaultdict(Counter), defaultdict(Counter)   # per source: assigned author counts
        for held in books:
            off = fold_offsets(own, books, author, held, L)
            known_rows = [(lead_of(sc, off)[0], lead_of(sc, off)[1] == author[ob]) for ob in books if ob != held
                          for sc in own[(ob, L)]]
            cal_rows = [(lead_of(sc, off)[0], False) for n in srcs if group[n] == "cal" for sc in fold[(held, L)][n]]
            test_known = own[(held, L)]
            test_str = [(n, sc) for n in srcs if group[n] == "test" for sc in fold[(held, L)][n]]
            n_known += len(test_known)
            n_str += len(test_str)
            for w in WEIGHTS:
                m = margin_w(known_rows, cal_rows, w)
                ok = bad = 0
                for sc in test_known:
                    ld, who = lead_of(sc, off)
                    if m is not None and ld >= m:
                        ok += who == author[held]
                        bad += who != author[held]
                agg[w]["right"] += ok
                agg[w]["wrong"] += bad
                for n, sc in test_str:
                    ld, who = lead_of(sc, off)
                    if m is not None and ld >= m:
                        agg[w]["claimed"] += 1
                        per_src[w][n] += 1
                if w == 6:                       # era part uses the x6 margin for 'claimed'
                    for n in srcs:
                        for sc in fold[(held, L)][n]:
                            ld, who = lead_of(sc, off)
                            era_top[n][who] += 1
                            if m is not None and ld >= m:
                                era_claim[n][who] += 1
        for n in srcs:
            src_n[n] = sum(era_top[n].values())
        src_test_total = Counter()
        for held in books:
            for n in srcs:
                if group[n] == "test":
                    src_test_total[n] += len(fold[(held, L)][n])
        print(f"\n=== streams of {L} words: {n_known} known, {n_str} stranger streams (tested) ===")
        print("calibration strangers weighted x | known called | of those right | strangers claimed | right if 1:1 | right if 1:5 "
              "| J. L. Kipling claimed | Poe claimed")
        for w in WEIGHTS:
            a = agg[w]
            A, B, C = a["right"] / n_known, a["wrong"] / n_known, a["claimed"] / n_str
            p11 = A / (A + B + C) if A + B + C else 0
            p15 = A / (A + B + 5 * C) if A + B + 5 * C else 0
            print(f"{'known only' if w == 0 else 'x%d' % w:>10} | {A + B:11.0%} | {A / max(A + B, 1e-9):13.0%} | {C:16.1%} | "
                  f"{p11:11.0%} | {p15:11.0%} | {per_src[w]['J. L. Kipling'] / src_test_total['J. L. Kipling']:20.0%} | "
                  f"{per_src[w]['Poe'] / src_test_total['Poe']:10.0%}")
        # ---- 2. era
        if L not in (600, 1500):
            continue
        print(f"\n--- era at {L} words: where each stranger source goes (top score after offsets; 'claimed' = clear best at x6) ---")
        print(f"{'source':22}{'year':>5}  {'Defoe':>6}{'Dickens':>8}{'Kipling':>8}  nearest-in-time  goes-to-nearest  claimed (as)")
        rows = []
        for n in srcs:
            if n not in YEAR:
                continue
            t = src_n[n]
            share = {a: era_top[n][a] / t for a in AUTH_YEAR}
            near = min(AUTH_YEAR, key=lambda a: abs(AUTH_YEAR[a] - YEAR[n]))
            cl = sum(era_claim[n].values()) / t
            rows.append((YEAR[n], n, share, near, cl))
        for yr, n, share, near, cl in sorted(rows):
            as_ = era_claim[n].most_common(1)[0][0] if era_claim[n] else "-"
            print(f"{n:22}{yr:5}  {share['Defoe']:6.0%}{share['Dickens']:8.0%}{share['Kipling']:8.0%}  {near:15} {share[near]:15.0%}  "
                  f"{cl:5.0%} ({as_})")
        years = [r[0] for r in rows]
        expect = [sum(r[2][a] * AUTH_YEAR[a] for a in AUTH_YEAR) for r in rows]
        rho = spearman(years, expect)
        agree = mean(r[2][r[3]] for r in rows)
        rng = random.Random(1)
        perm = []
        for _ in range(4000):
            ys = years[:]
            rng.shuffle(ys)
            perm.append(mean(r[2][min(AUTH_YEAR, key=lambda a: abs(AUTH_YEAR[a] - y))] for r, y in zip(rows, ys)))
        p = sum(x >= agree for x in perm) / len(perm)
        print(f"rank correlation of source year with the period of the author it is assigned to: {rho:+.2f}; "
              f"share of streams going to the nearest-in-time author {agree:.0%} (shuffling the years gives {mean(perm):.0%}, "
              f"p = {p:.3f}; {len(rows)} sources)")
        print("contemporaries (within 35 years of an author's period): share of their streams going to that author, against all other sources")
        for a, yr in AUTH_YEAR.items():
            near = [r for r in rows if abs(r[0] - yr) <= 35]
            far = [r for r in rows if abs(r[0] - yr) > 35]
            if near:
                print(f"   {a} ({yr}): {len(near)} contemporary sources -> {mean(r[2][a] for r in near):.0%} go to {a}; "
                      f"other {len(far)} sources -> {mean(r[2][a] for r in far):.0%}   ({', '.join(r[1] for r in near)})")
        # within-author time: does accuracy on the author's own books follow the book's year?
        for a in AUTH_YEAR:
            xs, ys = [], []
            for held in books:
                if author[held] == a and held in BOOK_YEAR:
                    off = fold_offsets(own, books, author, held, L)
                    xs.append(BOOK_YEAR[held])
                    ys.append(mean(lead_of(sc, off)[1] == a for sc in own[(held, L)]))
            print(f"   within {a}: {len(xs)} books, rank correlation of book year with share right {spearman(xs, ys):+.2f}")


if __name__ == "__main__":
    main(sys.argv[1])
