"""Broad table first, fine table loaded by the broad answer (ten authors in three branches), with and without feedback.

    python3 -m examples.hierarchy_text VECTORS.gz GENRE_DIR GUTENBERG_DIR OUT.txt

Branches: EARLY (Defoe, Swift, Fielding, Austen), VICTORIAN (Dickens, Stevenson, Twain), LATE (Kipling, Doyle, Chesterton).  The broad table is one web per
branch (the pooled books of its authors).  Readers, on windows of K passages:
  flat        one table of ten authors
  hard        broad answer picks the branch, only that branch's fine table is loaded
  two         the two best branches are loaded, the best author of the pair wins
  feedback    best branch first; if its fine answer is not accepted (margin + coverage below the claim level) the next branch is loaded; stops at the first
              accepted answer, or reports "none" when every branch is refused
Claim level: the 20th percentile (or 50th) of the fine score of known windows read in their own branch, so about 80% (or 50%) of known windows are accepted.
Strangers (Gutenberg, modern) show how often each reader wrongly claims.
"""
import sys
from collections import defaultdict
from statistics import mean, pstdev

from examples.many_authors import AUTHORS
from examples.strangers_text import prepare

GROUPS = {"Defoe": "EARLY", "Swift": "EARLY", "Fielding": "EARLY", "Austen": "EARLY",
          "Dickens": "VICT", "Stevenson": "VICT", "Twain": "VICT",
          "Kipling": "LATE", "Doyle": "LATE", "Chesterton": "LATE"}
GNAMES = ("EARLY", "VICT", "LATE")
MEMBERS = {g: [a for a in AUTHORS if GROUPS[a] == g] for g in GNAMES}


def main(vector_file, mdir, gdir, out):
    f = open(out, "w")

    def say(s=""):
        print(s, flush=True)
        f.write(s + "\n")

    d = prepare(vector_file, mdir, gdir, say, groups=GROUPS)
    rec, tested, gut, mod, author, auth = d["rec"], d["tested"], d["gut"], d["mod"], d["author"], d["auth"]

    # broad scores: class-balanced offsets over the three branches, cross-fitted over books
    base = defaultdict(lambda: defaultdict(list))
    for n in tested:
        for r in rec[n]:
            mu = mean(r["graw"].values())
            for g in GNAMES:
                base[GROUPS[auth(n)]][g].append((n, r["graw"][g] - mu))
    goff_all = {g: mean(mean(v for _, v in base[k][g]) for k in GNAMES) for g in GNAMES}
    for held in rec:
        off = goff_all if held not in REG_ else {g: mean(mean(v for ob, v in base[k][g] if ob != held) for k in GNAMES) for g in GNAMES}
        for r in rec[held]:
            mu = mean(r["graw"].values())
            r["gadj"] = {g: r["graw"][g] - mu - off[g] for g in GNAMES}

    def fine(adj, cov, cands):
        order = sorted(cands, key=lambda a: -adj[a])
        return order[0], adj[order[0]] - adj[order[1]], cov[order[0]]

    for K in (1, 5):
        def units(books, truth):
            out = []
            for n in books:
                for i in range(0, len(rec[n]) - K + 1, K):
                    w = rec[n][i:i + K]
                    out.append({"adj": {a: sum(x["adj"][a] for x in w) for a in AUTHORS},
                                "cov": {a: mean(x["cov"][a] for x in w) for a in AUTHORS},
                                "g": {g: sum(x["gadj"][g] for x in w) for g in GNAMES},
                                "truth": truth(n)})
            return out
        known = units(tested, auth)
        gs, ms = units(gut, lambda n: None), units(mod, lambda n: None)
        tg = lambda u: GROUPS[u["truth"]]
        # z for fine score, per branch (known windows read in their own branch) and for the flat table
        zs = {}
        for key, cands, sel in [(g, MEMBERS[g], [u for u in known if tg(u) == g]) for g in GNAMES] + [("flat", list(AUTHORS), known)]:
            m_, c_ = zip(*[fine(u["adj"], u["cov"], cands)[1:] for u in sel])
            zs[key] = (mean(m_), pstdev(m_) or 1.0, mean(c_), pstdev(c_) or 1.0)

        def score(u, key, cands):
            b, m_, c_ = fine(u["adj"], u["cov"], cands)
            z = zs[key]
            return b, (m_ - z[0]) / z[1] + (c_ - z[2]) / z[3]

        def read(u, how, thr, thr2=None):
            """-> (answer or None, branches loaded, authors loaded)"""
            if how == "flat":
                b, s = score(u, "flat", AUTHORS)
                return (b if s >= thr["flat"] else None), 1, len(AUTHORS)
            rank = sorted(GNAMES, key=lambda g: -u["g"][g])
            if how == "hard":
                g = rank[0]
                b, s = score(u, g, MEMBERS[g])
                return (b if s >= thr[g] else None), 1, len(MEMBERS[g])
            if how == "two":
                cands = MEMBERS[rank[0]] + MEMBERS[rank[1]]
                b, m_, c_ = fine(u["adj"], u["cov"], cands)
                # accept by the margin/coverage z of the branch the winner belongs to
                gb = GROUPS[b]
                z = zs[gb]
                s = (m_ - z[0]) / z[1] + (c_ - z[2]) / z[3]
                return (b if s >= thr[gb] else None), 2, len(cands)
            # feedback: "feedback" re-tests with the same claim level on each branch; "feedback2" asks more of every later branch
            # (the claim level moves up to the half-way point between the usual one and the best known window), because every extra
            # try is another chance to be wrongly accepted
            loaded = 0
            for i, g in enumerate(rank):
                loaded += len(MEMBERS[g])
                b, s = score(u, g, MEMBERS[g])
                t = thr[g] if (how == "feedback" or i == 0) else thr2[g]
                if s >= t:
                    return b, i + 1, loaded
            return None, 3, loaded

        say("\n=== windows of %d passage(s): %d known, %d Gutenberg strangers, %d modern strangers ===" % (K, len(known), len(gs), len(ms)))
        # routing
        r_ok = mean(max(GNAMES, key=u["g"].get) == tg(u) for u in known)
        r2_ok = mean(tg(u) in sorted(GNAMES, key=lambda g: -u["g"][g])[:2] for u in known)
        say("broad table: right branch first %.1f%%, within the best two %.1f%% (chance 33%%)" % (100 * r_ok, 100 * r2_ok))
        by = defaultdict(list)
        for u in known:
            by[tg(u)].append(max(GNAMES, key=u["g"].get) == tg(u))
        say("   by branch: " + ", ".join("%s %.0f%%" % (g, 100 * mean(v)) for g, v in by.items()))
        # forced answers (no claim level): flat vs hard
        forced = {"flat": mean(fine(u["adj"], u["cov"], AUTHORS)[0] == u["truth"] for u in known),
                  "hard": mean(fine(u["adj"], u["cov"], MEMBERS[max(GNAMES, key=u["g"].get)])[0] == u["truth"] for u in known),
                  "two": mean(fine(u["adj"], u["cov"], sum((MEMBERS[g] for g in sorted(GNAMES, key=lambda g: -u["g"][g])[:2]), []))[0] == u["truth"] for u in known)}
        say("forced answers (always answer): flat %.1f%%   hard %.1f%%   two branches %.1f%%" % (forced["flat"], forced["hard"], forced["two"]) if False else
            "forced answers (always answer): flat %.1f%%   hard %.1f%%   two branches %.1f%%" % tuple(100 * forced[k] for k in ("flat", "hard", "two")))
        for q in (0.2, 0.5):
            thr, thr2 = {}, {}
            for key, cands, sel in [(g, MEMBERS[g], [u for u in known if tg(u) == g]) for g in GNAMES] + [("flat", list(AUTHORS), known)]:
                sc = sorted(score(u, key, cands)[1] for u in sel)
                thr[key] = sc[int(q * len(sc))]
                thr2[key] = sc[int((q + (1 - q) / 2) * len(sc))]
            say("\nclaim level: refuse the lowest %d%% of known windows read in their own branch" % (100 * q))
            say("   %-9s %9s %9s %9s %9s %9s %9s" % ("reader", "answered", "right", "wrong", "strangers", "(modern)", "authors loaded"))
            say("   %-9s %9s %9s %9s %9s %9s %9s" % ("", "(known)", "of those", "(known)", "claimed", "claimed", "per window"))
            for how in ("flat", "hard", "two", "feedback", "feedback2"):
                rs = [read(u, how, thr, thr2) for u in known]
                ans = [(a, u["truth"]) for (a, _, _), u in zip(rs, known) if a is not None]
                gl = [read(u, how, thr, thr2) for u in gs]
                ml = [read(u, how, thr, thr2) for u in ms]
                say("   %-9s %8.1f%% %8.1f%% %8.1f%% %8.1f%% %8.1f%% %9.1f" % (
                    how, 100 * len(ans) / len(known), 100 * mean(a == t for a, t in ans), 100 * mean(a != t for a, t in ans) * len(ans) / len(known),
                    100 * mean(a is not None for a, _, _ in gl), 100 * mean(a is not None for a, _, _ in ml), mean(n for _, _, n in rs)))
    f.close()


from examples.many_authors import REG as REG_  # noqa: E402

if __name__ == "__main__":
    main(*sys.argv[1:5])
