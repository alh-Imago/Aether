"""Fetch a labelled reference library from Project Gutenberg (run it on your own machine; the sandbox cannot reach the site).

    python3 -m examples.gutenberg_fetch OUT_DIR [--per-kind 60] [--max-per-author 2] [--delay 2.5] [--zip]
                                        [--exclude "Kipling,Dickens,Defoe,Twain,Stevenson,Swift,Fielding,Doyle,Austen,Chesterton"]
                                        [--kinds novel,stories,essays,travel,history,memoir] [--seed 1] [--min-kb 120] [--max-mb 4]

Standard library only (Python 3.8+).  What it does:
  1. downloads Gutenberg's own catalogue (pg_catalog.csv, one file) once;
  2. keeps English text books, puts each in a KIND from its subject headings (short stories, essays, travel, history, biography/memoir,
     novel = fiction that is none of the others), drops duplicate titles and the authors in --exclude (the ten known authors, so the kind
     table learns from other writers);
  3. picks up to --per-kind books per kind, at most --max-per-author from one author, in a seeded random order;
  4. downloads each as plain text, waiting --delay seconds between requests (be polite: a few hundred books is fine; for thousands use
     Gutenberg's mirror/rsync instead), skipping files already there, so it can be stopped and started again;
  5. writes OUT_DIR/<kind>/<id>_<author>_<title>.txt and OUT_DIR/manifest.csv (id, kind, author, title, subjects, kilobytes);
  6. with --zip also makes OUT_DIR.zip, the one file to send back.
Books under --min-kb (short pieces) and over --max-mb (collected works) are skipped and do not count toward the quota.
"""
import argparse
import csv
import io
import os
import random
import re
import shutil
import sys
import time
import urllib.error
import urllib.request

CATALOG = "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv"
TEXT = "https://www.gutenberg.org/cache/epub/{id}/pg{id}.txt"
AGENT = "aether-research-fetch/1.0 (personal research; polite 2.5 s delay)"
DEFAULT_EXCLUDE = "Kipling,Dickens,Defoe,Twain,Stevenson,Swift,Fielding,Doyle,Austen,Chesterton"


def kind_of(subjects, bookshelves=""):
    """One kind from the subject headings (first match in this order), or None."""
    s = (subjects + " ; " + bookshelves).lower()
    if "short stories" in s:
        return "stories"
    if "essays" in s or "addresses, essays, lectures" in s:
        return "essays"
    if "description and travel" in s or "voyages and travels" in s:
        return "travel"
    if "autobiograph" in s or "biography" in s or "diaries" in s:
        return "memoir"
    if "fiction" in s or "novel" in s:
        return "novel"
    if re.search(r"\bhistory\b", s):
        return "history"
    return None


def candidates(rows, kinds, exclude, seed):
    """rows: catalogue dicts.  Returns {kind: [row, ...]} in a seeded random order, duplicates and excluded authors removed."""
    seen, out = set(), {k: [] for k in kinds}
    for r in rows:
        if r.get("Type") != "Text" or not r.get("Language", "").strip() == "en":
            continue
        author = r.get("Authors", "")
        if any(x and x.lower() in author.lower() for x in exclude):
            continue
        k = kind_of(r.get("Subjects", ""), r.get("Bookshelves", ""))
        if k not in out:
            continue
        key = (author.lower(), re.sub(r"\W+", " ", r.get("Title", "").lower()).strip())
        if key in seen or not author:
            continue
        seen.add(key)
        out[k].append(r)
    rng = random.Random(seed)
    for v in out.values():
        rng.shuffle(v)
    return out


def pick(rows_by_kind, per_kind, max_per_author):
    """Order of attempts: the shuffled list per kind, skipping an author once max_per_author of theirs are queued."""
    plan = {}
    for k, rows in rows_by_kind.items():
        count, chosen = {}, []
        for r in rows:
            a = r["Authors"].split(";")[0].strip().lower()
            if count.get(a, 0) >= max_per_author:
                continue
            count[a] = count.get(a, 0) + 1
            chosen.append(r)
        plan[k] = chosen
    return plan


def safe(s, n=40):
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")[:n] or "x"


def get(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": AGENT})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return None
            time.sleep(5 * (i + 1))
        except Exception:
            time.sleep(5 * (i + 1))
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--per-kind", type=int, default=60)
    ap.add_argument("--max-per-author", type=int, default=2)
    ap.add_argument("--delay", type=float, default=2.5)
    ap.add_argument("--exclude", default=DEFAULT_EXCLUDE)
    ap.add_argument("--kinds", default="novel,stories,essays,travel,history,memoir")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--min-kb", type=int, default=120)
    ap.add_argument("--max-mb", type=int, default=4)
    ap.add_argument("--zip", action="store_true")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    cat_path = os.path.join(a.out, "pg_catalog.csv")
    if not os.path.exists(cat_path):
        print("downloading the catalogue ...", flush=True)
        data = get(CATALOG)
        if not data:
            sys.exit("could not download the catalogue (is gutenberg.org reachable from this machine?)")
        open(cat_path, "wb").write(data)
    rows = list(csv.DictReader(io.StringIO(open(cat_path, encoding="utf-8", errors="replace").read())))
    kinds = [k.strip() for k in a.kinds.split(",") if k.strip()]
    plan = pick(candidates(rows, kinds, [x.strip() for x in a.exclude.split(",")], a.seed), a.per_kind, a.max_per_author)
    manifest = os.path.join(a.out, "manifest.csv")
    kept = {}
    if os.path.exists(manifest):
        for r in csv.DictReader(open(manifest, encoding="utf-8")):
            kept.setdefault(r["kind"], []).append(r)
    done_ids = {r["id"] for v in kept.values() for r in v}
    new_file = not os.path.exists(manifest)
    mf = open(manifest, "a", newline="", encoding="utf-8")
    w = csv.writer(mf)
    if new_file:
        w.writerow(["id", "kind", "author", "title", "subjects", "kilobytes"])
    for k in kinds:
        os.makedirs(os.path.join(a.out, k), exist_ok=True)
        have = len(kept.get(k, []))
        print("%s: %d candidates, %d already here, want %d" % (k, len(plan[k]), have, a.per_kind), flush=True)
        for r in plan[k]:
            if have >= a.per_kind:
                break
            bid = r["Text#"]
            if bid in done_ids:
                continue
            time.sleep(a.delay)
            data = get(TEXT.format(id=bid))
            if not data or len(data) < a.min_kb * 1024 or len(data) > a.max_mb * 1024 * 1024:
                continue
            name = "%s_%s_%s.txt" % (bid, safe(r["Authors"].split(",")[0]), safe(r["Title"]))
            open(os.path.join(a.out, k, name), "wb").write(data)
            w.writerow([bid, k, r["Authors"], r["Title"], r.get("Subjects", "")[:200], len(data) // 1024])
            mf.flush()
            have += 1
            print("   %3d/%d  %s  %s" % (have, a.per_kind, r["Authors"].split(";")[0][:28], r["Title"][:50]), flush=True)
    mf.close()
    if a.zip:
        z = shutil.make_archive(a.out.rstrip("/"), "zip", a.out)
        print("zip ready:", z)


if __name__ == "__main__":
    main()
