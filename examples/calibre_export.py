"""Export a labelled sample of a Calibre library as plain text (run it on your own machine; this chat has no way into your folders).

    python3 -m examples.calibre_export LIBRARY_DIR --list-tags                  show the commonest tags and formats first
    python3 -m examples.calibre_export LIBRARY_DIR OUT_DIR [--per-kind 60] [--max-per-author 2] [--min-words 30000]
                                       [--exclude "Kipling,Dickens,..."] [--map "novel=Fiction,Novels;essays=Essays;..."] [--zip]

LIBRARY_DIR is the Calibre folder (the one holding metadata.db), e.g. /media/alan/InternalHDD/SambaShare/Calibre.
Standard library only.  Reads metadata.db (read-only), takes books that have a .txt, .epub or .html copy (no PDF, MOBI or AZW: those
need converters), turns EPUB/HTML into plain text, and files each book under a KIND chosen from its Calibre tags:
    --map "kind=tag1,tag2;kind=tag3"   a book goes to the first kind whose tags (case-insensitive, substring) match one of its tags.
The default map is a guess (fiction -> novel, short stories, essays, travel, history, biography/memoir); run --list-tags first and
write your own map if your tags differ.  Books with no matching kind go to "other" (kept, so a topic table can use them later).
The ten known authors are left out by default (--exclude) so the kind table learns from other writers.  At most --max-per-author
books from one author per kind.  Output: OUT_DIR/<kind>/<id>_<author>_<title>.txt, OUT_DIR/manifest.csv; with --zip also OUT_DIR.zip.
"""
import argparse
import csv
import html
import os
import re
import shutil
import sqlite3
import sys
import zipfile
from collections import Counter
from html.parser import HTMLParser

DEFAULT_EXCLUDE = "Kipling,Dickens,Defoe,Twain,Stevenson,Swift,Fielding,Doyle,Austen,Chesterton"
DEFAULT_MAP = ("stories=short stories,short story;essays=essays,essay;travel=travel,voyages;"
               "memoir=biograph,autobiograph,memoir,diaries;history=history;novel=fiction,novel,literature")
FORMATS = ("TXT", "EPUB", "HTML", "HTM")
BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "blockquote"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.skip += 1
        if tag in BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self.skip = max(0, self.skip - 1)
        if tag in BLOCK:
            self.out.append("\n")

    def handle_data(self, d):
        if not self.skip:
            self.out.append(d)


def html_to_text(s):
    p = _Text()
    p.feed(s)
    t = html.unescape("".join(p.out))
    return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", t)).strip()


def read_book(path, fmt):
    if fmt == "TXT":
        return open(path, encoding="utf-8", errors="replace").read()
    if fmt in ("HTML", "HTM"):
        return html_to_text(open(path, encoding="utf-8", errors="replace").read())
    with zipfile.ZipFile(path) as z:
        names = sorted(n for n in z.namelist() if n.lower().endswith((".xhtml", ".html", ".htm")))
        return "\n\n".join(html_to_text(z.read(n).decode("utf-8", errors="replace")) for n in names)


def parse_map(s):
    out = []
    for part in s.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out.append((k.strip(), [x.strip().lower() for x in v.split(",") if x.strip()]))
    return out


def kind_of(tags, kmap):
    low = [t.lower() for t in tags]
    for kind, keys in kmap:
        if any(k in t for k in keys for t in low):
            return kind
    return "other"


def books(lib):
    db = sqlite3.connect("file:%s?mode=ro" % os.path.join(lib, "metadata.db"), uri=True)
    rows = db.execute("select id, title, author_sort, path from books").fetchall()
    tags = {}
    for b, t in db.execute("select l.book, t.name from books_tags_link l join tags t on t.id = l.tag"):
        tags.setdefault(b, []).append(t)
    fmts = {}
    for b, f, n in db.execute("select book, format, name from data"):
        fmts.setdefault(b, []).append((f.upper(), n))
    out = []
    for b, title, author, path in rows:
        for f, n in fmts.get(b, []):
            if f in FORMATS:
                out.append({"id": b, "title": title, "author": author or "", "tags": tags.get(b, []),
                            "file": os.path.join(lib, path, "%s.%s" % (n, f.lower())), "fmt": f})
                break
    return out, fmts, tags


def safe(s, n=40):
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")[:n] or "x"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("library")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--list-tags", action="store_true")
    ap.add_argument("--per-kind", type=int, default=60)
    ap.add_argument("--max-per-author", type=int, default=2)
    ap.add_argument("--min-words", type=int, default=30000)
    ap.add_argument("--exclude", default=DEFAULT_EXCLUDE)
    ap.add_argument("--map", default=DEFAULT_MAP)
    ap.add_argument("--skip", default="", help="comma list of kinds not to export, e.g. other,erotica")
    ap.add_argument("--max-words", type=int, default=0, help="keep only the first N words of each book (0 = whole book); keeps the zip small")
    ap.add_argument("--zip", action="store_true")
    a = ap.parse_args(argv)
    skip = {x.strip() for x in a.skip.split(",") if x.strip()}
    allb, fmts, tags = books(a.library)
    if a.list_tags or not a.out:
        print("books with a usable copy (txt/epub/html): %d of %d in the library" % (len(allb), len(fmts)))
        print("formats in the library:", ", ".join("%s %d" % kv for kv in Counter(f for v in fmts.values() for f, _ in v).most_common(10)))
        print("commonest tags:")
        for t, c in Counter(t for v in tags.values() for t in v).most_common(60):
            print("   %5d  %s" % (c, t))
        return
    kmap = parse_map(a.map)
    excl = [x.strip().lower() for x in a.exclude.split(",") if x.strip()]
    os.makedirs(a.out, exist_ok=True)
    mf = open(os.path.join(a.out, "manifest.csv"), "w", newline="", encoding="utf-8")
    w = csv.writer(mf)
    w.writerow(["id", "kind", "author", "title", "tags", "words", "format"])
    count, per_author = Counter(), Counter()
    for b in sorted(allb, key=lambda x: x["id"]):
        if any(x in b["author"].lower() for x in excl):
            continue
        kind = kind_of(b["tags"], kmap)
        if kind in skip:
            continue
        if count[kind] >= a.per_kind or per_author[(kind, b["author"])] >= a.max_per_author:
            continue
        try:
            text = read_book(b["file"], b["fmt"])
        except Exception as e:
            print("   skipped %s (%s)" % (b["title"][:40], e))
            continue
        words = len(text.split())
        if words < a.min_words:
            continue
        if a.max_words and words > a.max_words:
            text = " ".join(text.split(" ")[:a.max_words]) if "\n" not in text else "\n".join(text.split("\n")[:max(1, int(len(text.split("\n")) * a.max_words / words))])
            words = len(text.split())
        os.makedirs(os.path.join(a.out, kind), exist_ok=True)
        name = "%d_%s_%s.txt" % (b["id"], safe(b["author"].split(",")[0]), safe(b["title"]))
        open(os.path.join(a.out, kind, name), "w", encoding="utf-8").write(text)
        w.writerow([b["id"], kind, b["author"], b["title"], "; ".join(b["tags"])[:200], words, b["fmt"]])
        count[kind] += 1
        per_author[(kind, b["author"])] += 1
        print("%-8s %3d  %s  %s" % (kind, count[kind], b["author"][:28], b["title"][:50]), flush=True)
    mf.close()
    print("\nkept: " + ", ".join("%s %d" % kv for kv in sorted(count.items())))
    if a.zip:
        print("zip ready:", shutil.make_archive(a.out.rstrip("/"), "zip", a.out))


if __name__ == "__main__":
    main()
