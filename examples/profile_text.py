"""Calibrated confidence profile on the ten authors, with real outsiders.

    python3 -m examples.profile_text VECTORS.gz GENRE_DIR GUTENBERG_DIR OUT.txt

Units are windows of 5 passages (3,000 words).  Score = margin + coverage as z-scores (known windows).  A calibrator maps the score to the share of
windows that were a true known author and named right, using 50/50 weight between known and stranger windows.  Two folds: known books and Gutenberg /
modern authors are split by parity, the calibrator is fitted on one half and tested on the other, and the folds are swapped.  Reported per level:
what the windows in that level really were, and the reliability of the stated p_right.
"""
import sys
import zlib
from collections import Counter
from statistics import mean, pstdev

from examples.strangers_text import prepare, stats_of
from vm.profile import Calibrator, LEVELS, level, profile
from examples.many_authors import AUTHORS

K = 5


def main(vector_file, mdir, gdir, out):
    f = open(out, "w")

    def say(s=""):
        print(s, flush=True)
        f.write(s + "\n")

    d = prepare(vector_file, mdir, gdir, say)
    rec, tested, gut, mod, author, auth = d["rec"], d["tested"], d["gut"], d["mod"], d["author"], d["auth"]

    def units(books, kind):
        out = []
        for n in books:
            for i in range(0, len(rec[n]) - K + 1, K):
                w = rec[n][i:i + K]
                s, b = stats_of(w)
                adj = {a: sum(x["adj"][a] for x in w) for a in AUTHORS}
                order = sorted(AUTHORS, key=lambda a: -adj[a])
                cons = mean(max(AUTHORS, key=x["adj"].get) == b for x in w)
                out.append({"book": n, "kind": kind, "s": s, "find": b, "run": order[1], "cons": cons,
                            "right": kind == "known" and auth(n) == b,
                            "fold": (zlib.crc32(author[n].encode()) % 2) if kind != "known" else (tested.index(n) % 2)})
        return out

    known, g, m = units(tested, "known"), units(gut, "gut"), units(mod, "mod")
    z = {k: (mean(u["s"][k] for u in known), pstdev([u["s"][k] for u in known]) or 1.0) for k in ("margin", "coverage")}
    for u in known + g + m:
        u["score"] = sum((u["s"][k] - z[k][0]) / z[k][1] for k in z)
    say("%d known windows, %d Gutenberg stranger windows, %d modern stranger windows (5 passages = 3,000 words)" % (len(known), len(g), len(m)))

    rows = []            # (unit, level, p, weight)
    for fold in (0, 1):
        cal_k = [u for u in known if u["fold"] == fold]
        cal_s = [u for u in g if u["fold"] == fold]
        test_k = [u for u in known if u["fold"] != fold]
        test_s = [u for u in g + m if u["fold"] != fold]
        wk = 1.0
        ws = len(cal_k) / len(cal_s)
        c = Calibrator().fit([u["score"] for u in cal_k + cal_s], [1.0 if u["right"] else 0.0 for u in cal_k + cal_s],
                             [wk] * len(cal_k) + [ws] * len(cal_s))
        wts = len(test_k) / len(test_s)
        for u in test_k:
            rows.append((u, c(u["score"]), 1.0))
        for u in test_s:
            rows.append((u, c(u["score"]), wts))

    names = [n for n, _ in LEVELS]
    say("\nWhat the windows in each level really were (strangers weighted so known and strangers count equally, as the calibrator assumed)")
    say("   %-16s %8s %9s %9s %10s %10s   %s" % ("level", "windows", "known and", "known but", "strangers", "stated", "of known windows"))
    say("   %-16s %8s %9s %9s %10s %10s" % ("", "", "right", "wrong", "(same era+modern)", "p_right"))
    tot_k = sum(1 for u, _, _ in rows if u["kind"] == "known")
    for nme in names:
        sel = [(u, p, w) for u, p, w in rows if level(p) == nme]
        if not sel:
            continue
        W = sum(w for _, _, w in sel)
        r = sum(w for u, _, w in sel if u["right"]) / W
        kw = sum(w for u, _, w in sel if u["kind"] == "known" and not u["right"]) / W
        st = sum(w for u, _, w in sel if u["kind"] != "known") / W
        pm = sum(p * w for _, p, w in sel) / W
        share = sum(1 for u, _, _ in sel if u["kind"] == "known") / tot_k
        say("   %-16s %8d %8.1f%% %8.1f%% %9.1f%% %9.1f%%   %.1f%% of known windows" % (nme, len(sel), 100 * r, 100 * kw, 100 * st, 100 * pm, 100 * share))
    for kind, lab in (("gut", "same-era strangers"), ("mod", "modern strangers")):
        sel = [(u, p) for u, p, _ in rows if u["kind"] == kind]
        c = Counter(level(p) for _, p in sel)
        say("   %-20s placed: %s" % (lab, ", ".join("%s %.0f%%" % (n, 100 * c[n] / len(sel)) for n in names)))

    say("\nReliability of the stated p_right (equal-weight known/stranger): stated range -> really right")
    pts = sorted(rows, key=lambda t: t[1])
    nb, ece = 8, 0.0
    totw = sum(w for _, _, w in pts)
    for i in range(nb):
        seg = pts[i * len(pts) // nb:(i + 1) * len(pts) // nb]
        W = sum(w for _, _, w in seg)
        st = sum(p * w for _, p, w in seg) / W
        ob = sum(w for u, _, w in seg if u["right"]) / W
        ece += W / totw * abs(st - ob)
        say("   stated %.2f   really right %.2f   (%d windows)" % (st, ob, len(seg)))
    say("   mean gap between stated and real: %.3f" % ece)

    say("\nExample profiles (test windows)")
    c = Calibrator().fit([u["score"] for u in known + g], [1.0 if u["right"] else 0.0 for u in known + g],
                         [1.0] * len(known) + [len(known) / len(g)] * len(g))
    shown = Counter()
    for u in known + g + m:
        p = c(u["score"])
        key = (u["kind"], level(p))
        if shown[key] or (u["kind"] != "known" and shown[(u["kind"], "any")] >= 2):
            continue
        shown[key] += 1
        shown[(u["kind"], "any")] += 1
        rr = profile(u["find"], u["run"], u["s"]["margin"], u["s"]["coverage"], u["cons"], p)
        say("   %-6s (%s): %s" % (u["kind"], auth(u["book"]) if u["kind"] == "known" else author[u["book"]][:22], rr))
    f.close()


if __name__ == "__main__":
    main(*sys.argv[1:5])
