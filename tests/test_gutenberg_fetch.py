import csv
import os

from examples import gutenberg_fetch as g


def row(i, title, author, subjects, lang="en", typ="Text"):
    return {"Text#": str(i), "Type": typ, "Title": title, "Language": lang, "Authors": author, "Subjects": subjects, "Bookshelves": ""}


ROWS = [
    row(1, "A Tale", "Smith, Ann, 1800-1870", "England -- Fiction"),
    row(2, "Tales", "Jones, Bob, 1850-1900", "Short stories; Fiction"),
    row(3, "On Things", "Lee, Cy, 1820-1890", "Essays"),
    row(4, "Voyage", "Kay, Di, 1830-1899", "Voyages and travels"),
    row(5, "A History of X", "Poe, Ed, 1810-1880", "X -- History"),
    row(6, "My Life", "Roe, Flo, 1840-1920", "Autobiography"),
    row(7, "Dickens Book", "Dickens, Charles, 1812-1870", "England -- Fiction"),
    row(8, "A Tale", "Smith, Ann, 1800-1870", "England -- Fiction"),       # duplicate title
    row(9, "Ein Buch", "Mann, Tom", "Fiction", lang="de"),
    row(10, "Another", "Smith, Ann, 1800-1870", "Fiction"),
    row(11, "Third", "Smith, Ann, 1800-1870", "Fiction"),
    row(12, "Sound", "Aud, Io", "Fiction", typ="Sound"),
]


def test_kinds_and_filters():
    assert g.kind_of("Short stories; Fiction") == "stories"
    assert g.kind_of("Voyages and travels") == "travel"
    assert g.kind_of("X -- History") == "history"
    assert g.kind_of("England -- Fiction -- History") == "novel"
    c = g.candidates(ROWS, ["novel", "stories", "essays", "travel", "history", "memoir"], ["Dickens"], 1)
    ids = {r["Text#"] for v in c.values() for r in v}
    assert "7" not in ids and "9" not in ids and "12" not in ids and ("1" in ids) != ("8" in ids)
    plan = g.pick(c, 10, 2)
    assert sum(1 for r in plan["novel"] if "Smith" in r["Authors"]) == 2


def test_main_downloads_and_resumes(tmp_path, monkeypatch):
    out = tmp_path / "lib"
    os.makedirs(out)
    with open(out / "pg_catalog.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(ROWS[0]))
        w.writeheader()
        w.writerows(ROWS)
    calls = []
    monkeypatch.setattr(g, "get", lambda url, tries=3: (calls.append(url), b"x" * 130 * 1024)[1])
    g.main([str(out), "--per-kind", "2", "--delay", "0", "--exclude", "Dickens"])
    first = len(calls)
    assert first >= 5 and (out / "manifest.csv").exists()
    g.main([str(out), "--per-kind", "2", "--delay", "0", "--exclude", "Dickens"])
    assert len(calls) == first                      # nothing downloaded twice
