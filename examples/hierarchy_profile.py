"""Hierarchy with calibration of the whole procedure (ten authors, three branches, windows of 5 passages).

    python3 -m examples.hierarchy_profile VECTORS.gz GENRE_DIR GUTENBERG_DIR OUT.txt

Each try of a branch (first, second, third in the broad ranking) has its own calibrator: fine score (margin + coverage z within that branch) -> share of
windows that were a known author named right by that try, known and stranger windows weighted equally, fitted on one half of the books / authors and
tested on the other (folds swapped).  Readers:
  flat        one table of ten authors, calibrated
  hard        first branch only, calibrated
  feedback    try branches in broad order; stop at the first whose calibrated p reaches 0.70 ("likely"); if none does, answer with the try that had the best p
Reported: the same level table as the single-table profile (what the windows in each level really were), claimed strangers at "likely" or better, authors loaded.
"""
import sys
import zlib
from collections import Counter, defaultdict
from statistics import mean, pstdev

from examples.hierarchy_text import GNAMES, GROUPS, MEMBERS
from examples.many_authors import AUTHORS, REG
from examples.strangers_text import prepare
from vm.profile import Calibrator, LEVELS, level

K = 5
STOP = 0.70


def main(vector_file, mdir, gdir, out):
    f = open(out, "w")

    def say(s=""):
        print(s, flush=True)
        f.write(s + "\n")

    d = prepare(vector_file, mdir, gdir, say, groups=GROUPS)
    rec, tested, gut, mod, author, auth = d["rec"], d["tested"], d["gut"], d["mod"], d["author"], d["auth"]
    base = defaultdict(lambda: defaultdict(list))
    for n in tested:
        for r in rec[n]:
            mu = mean(r["graw"].values())
            for g in GNAMES:
                base[GROUPS[auth(n)]][g].append((n, r["graw"][g] - mu))
    goff_all = {g: mean(mean(v for _, v in base[k][g]) for k in GNAMES) for g in GNAMES}
    for held in rec:
        off = goff_all if held not in REG else {g: mean(mean(v for ob, v in base[k][g] if ob != held) for k in GNAMES) for g in GNAMES}
        for r in rec[held]:
            mu = mean(r["graw"].values())
            r["gadj"] = {g: r["graw"][g] - mu - off[g] for g in GNAMES}

    def fine(adj, cov, cands):
        o = sorted(cands, key=lambda a: -adj[a])
        return o[0], adj[o[0]] - adj[o[1]], cov[o[0]]

    def units(books, kind):
        out = []
        for n in books:
            for i in range(0, len(rec[n]) - K + 1, K):
                w = rec[n][i:i + K]
                out.append({"book": n, "kind": kind, "adj": {a: sum(x["adj"][a] for x in w) for a in AUTHORS},
                            "cov": {a: mean(x["cov"][a] for x in w) for a in AUTHORS},
                            "g": {g: sum(x["gadj"][g] for x in w) for g in GNAMES},
                            "fold": (zlib.crc32(author[n].encode()) % 2) if kind != "known" else (tested.index(n) % 2)})
        return out

    known, g_, m_ = units(tested, "known"), units(gut, "gut"), units(mod, "mod")
    allu = known + g_ + m_
    # z of margin and coverage per branch (known windows in their own branch) and for the flat table
    zs = {}
    for key, cands, sel in [(g, MEMBERS[g], [u for u in known if GROUPS[auth(u["book"])] == g]) for g in GNAMES] + [("flat", list(AUTHORS), known)]:
        ms_, cs_ = zip(*[fine(u["adj"], u["cov"], cands)[1:] for u in sel])
        zs[key] = (mean(ms_), pstdev(ms_) or 1.0, mean(cs_), pstdev(cs_) or 1.0)

    def zscore(u, key, cands):
        b, m, c = fine(u["adj"], u["cov"], cands)
        z = zs[key]
        return b, (m - z[0]) / z[1] + (c - z[2]) / z[3]

    for u in allu:
        u["rank"] = sorted(GNAMES, key=lambda g: -u["g"][g])
        u["tries"] = [zscore(u, g, MEMBERS[g]) for g in u["rank"]]          # (answer, z) for the first, second, third branch
        u["flat"] = zscore(u, "flat", AUTHORS)
        t = auth(u["book"]) if u["kind"] == "known" else None
        u["ok_try"] = [u["kind"] == "known" and b == t for b, _ in u["tries"]]
        u["ok_flat"] = u["kind"] == "known" and u["flat"][0] == t

    readers = ("flat", "hard", "feedback")
    rows = {r: [] for r in readers}       # (unit, answer, p, weight, loaded)
    for fold in (0, 1):
        ck = [u for u in known if u["fold"] == fold]
        cs = [u for u in g_ if u["fold"] == fold]
        tk = [u for u in known if u["fold"] != fold]
        ts = [u for u in g_ + m_ if u["fold"] != fold]
        wcal = [1.0] * len(ck) + [len(ck) / len(cs)] * len(cs)
        cal = ck + cs
        cflat = Calibrator().fit([u["flat"][1] for u in cal], [float(u["ok_flat"]) for u in cal], wcal)
        ctry = [Calibrator().fit([u["tries"][i][1] for u in cal], [float(u["ok_try"][i]) for u in cal], wcal) for i in range(3)]
        for units_, wt in ((tk, 1.0), (ts, len(tk) / len(ts))):
            for u in units_:
                rows["flat"].append((u, u["flat"][0], cflat(u["flat"][1]), wt, 10))
                rows["hard"].append((u, u["tries"][0][0], ctry[0](u["tries"][0][1]), wt, len(MEMBERS[u["rank"][0]])))
                best, loaded = None, 0
                for i in range(3):
                    loaded += len(MEMBERS[u["rank"][i]])
                    p = ctry[i](u["tries"][i][1])
                    if best is None or p > best[1]:
                        best = (u["tries"][i][0], p)
                    if p >= STOP:
                        break
                rows["feedback"].append((u, best[0], best[1], wt, loaded))

    tot_k = len(known)
    for r in readers:
        say("\n=== %s ===" % r)
        say("   %-16s %8s %9s %9s %10s %9s   %s" % ("level", "windows", "known and", "known but", "strangers", "stated", "share of known"))
        say("   %-16s %8s %9s %9s %10s %9s" % ("", "", "right", "wrong", "(weighted)", "p_right"))
        for nme, _ in LEVELS:
            sel = [t for t in rows[r] if level(t[2]) == nme]
            if not sel:
                continue
            W = sum(t[3] for t in sel)
            right = sum(t[3] for t in sel if t[0]["kind"] == "known" and t[1] == auth(t[0]["book"])) / W
            kw = sum(t[3] for t in sel if t[0]["kind"] == "known" and t[1] != auth(t[0]["book"])) / W
            st = sum(t[3] for t in sel if t[0]["kind"] != "known") / W
            pm = sum(t[2] * t[3] for t in sel) / W
            sk = sum(1 for t in sel if t[0]["kind"] == "known") / tot_k
            say("   %-16s %8d %8.1f%% %8.1f%% %9.1f%% %8.1f%%   %.1f%%" % (nme, len(sel), 100 * right, 100 * kw, 100 * st, 100 * pm, 100 * sk))
        # at likely or better
        sel = [t for t in rows[r] if t[2] >= 0.70]
        kn = [t for t in sel if t[0]["kind"] == "known"]
        gs = [t for t in sel if t[0]["kind"] == "gut"]
        ms = [t for t in sel if t[0]["kind"] == "mod"]
        ng = sum(1 for t in rows[r] if t[0]["kind"] == "gut")
        nm = sum(1 for t in rows[r] if t[0]["kind"] == "mod")
        say("   at 'likely' or better: %.1f%% of known windows answered, %.1f%% of those right; strangers claimed %.1f%% same-era, %.1f%% modern" % (
            100 * len(kn) / tot_k, 100 * mean(t[1] == auth(t[0]["book"]) for t in kn), 100 * len(gs) / ng, 100 * len(ms) / nm))
        say("   authors loaded per window: %.1f" % mean(t[4] for t in rows[r]))
        pts = sorted(rows[r], key=lambda t: t[2])
        totw = sum(t[3] for t in pts)
        ece = 0.0
        for i in range(8):
            seg = pts[i * len(pts) // 8:(i + 1) * len(pts) // 8]
            W = sum(t[3] for t in seg)
            ece += W / totw * abs(sum(t[2] * t[3] for t in seg) / W - sum(t[3] for t in seg if t[0]["kind"] == "known" and t[1] == auth(t[0]["book"])) / W)
        say("   mean gap between stated and real: %.3f" % ece)
    f.close()


if __name__ == "__main__":
    main(*sys.argv[1:5])
