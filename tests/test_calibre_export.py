import os
import sqlite3
import zipfile

from examples import calibre_export as c


def make_library(root):
    db = sqlite3.connect(os.path.join(root, "metadata.db"))
    db.executescript("""create table books(id integer primary key, title text, author_sort text, path text);
        create table tags(id integer primary key, name text);
        create table books_tags_link(id integer primary key, book integer, tag integer);
        create table data(id integer primary key, book integer, format text, name text);""")
    rows = [(1, "Tale", "Smith, Ann", "Smith/Tale (1)", "Fiction", "txt"), (2, "Voyage", "Kay, Di", "Kay/Voyage (2)", "Travel", "epub"),
            (3, "Dickens Thing", "Dickens, Charles", "D/Thing (3)", "Fiction", "txt"), (4, "Scan", "Poe, Ed", "Poe/Scan (4)", "History", "pdf")]
    for i, (b, t, a, p, tag, f) in enumerate(rows, 1):
        db.execute("insert into books values (?,?,?,?)", (b, t, a, p))
        db.execute("insert into tags values (?,?)", (i, tag))
        db.execute("insert into books_tags_link values (?,?,?)", (i, b, i))
        db.execute("insert into data values (?,?,?,?)", (i, b, f.upper(), "book"))
        os.makedirs(os.path.join(root, p))
        path = os.path.join(root, p, "book." + f)
        if f == "txt":
            open(path, "w").write("word " * 50)
        elif f == "epub":
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("ch1.xhtml", "<html><head><title>x</title></head><body><p>Hello <b>there</b> friend</p><p>" + "more " * 50 + "</p></body></html>")
        else:
            open(path, "wb").write(b"%PDF")
    db.commit()


def test_export(tmp_path):
    lib, out = tmp_path / "lib", tmp_path / "out"
    os.makedirs(lib)
    make_library(str(lib))
    c.main([str(lib), str(out), "--min-words", "20"])
    names = sorted(os.listdir(out))
    assert "novel" in names and "travel" in names and "manifest.csv" in names
    assert not any("Dickens" in n for d in names if os.path.isdir(out / d) for n in os.listdir(out / d))   # excluded author
    assert not os.path.exists(out / "history")                                                         # pdf not read
    assert "Hello there friend" in open(next((out / "travel").iterdir())).read()


def test_skip_and_cap(tmp_path):
    lib, out = tmp_path / "lib", tmp_path / "out"
    os.makedirs(lib)
    make_library(str(lib))
    c.main([str(lib), str(out), "--min-words", "20", "--skip", "travel", "--max-words", "30"])
    assert not os.path.exists(out / "travel")
    f = next((out / "novel").iterdir())
    assert len(open(f).read().split()) <= 35
