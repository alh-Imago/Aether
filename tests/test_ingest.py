import unittest

from vm.ingest import names_from, table_text, web_from, words


class IngestTests(unittest.TestCase):
    def test_names_are_the_commonest_and_fit_a_byte(self):
        names = names_from("a b a c a b d".split(), 2)
        self.assertEqual(sorted(names), ["a", "b"])
        self.assertEqual(sorted(names.values()), [1, 2])
        with self.assertRaises(ValueError):
            names_from(["a"], 256)

    def test_web_holds_direction(self):
        text = ("door key " * 6).split()
        names = names_from(text)
        web = web_from(text, names, window=1, min_count=1)
        s, lean = web[("door", "key")]
        self.assertGreaterEqual(s, 3)
        self.assertGreater(lean, 0)
        self.assertLess(web[("key", "door")][1], 0)   # the rarer order leans the other way

    def test_min_count_and_window(self):
        text = "a b c a b c".split()
        names = names_from(text)
        self.assertNotIn(("a", "c"), web_from(text, names, window=1, min_count=1))
        self.assertIn(("a", "c"), web_from(text, names, window=2, min_count=1))
        self.assertEqual(web_from(text, names, window=1, min_count=5), {})

    def test_table_text_reads_back_as_a_table(self):
        names = names_from("x y x".split())
        self.assertEqual(table_text(names), "x = 1\ny = 2")


if __name__ == "__main__":
    unittest.main()


class WordsTests(unittest.TestCase):
    def test_straight_and_curly_apostrophes_give_the_same_words(self):
        straight = "Don't say it's the Dame's fault, o'clock."
        curly = "Don\u2019t say it\u2019s the Dame\u2019s fault, o\u2019clock."
        self.assertEqual(words(straight), words(curly))
        self.assertEqual(words(curly), ["don't", "say", "it's", "the", "dame's", "fault", "o'clock"])

    def test_quotes_around_a_word_are_not_part_of_it(self):
        self.assertEqual(words("\u2018hello\u2019 and \u201cthere\u201d"), ["hello", "and", "there"])


class ContextFileFromTextTests(unittest.TestCase):
    def test_the_made_file_is_one_the_loader_accepts(self):
        from vm import jobs
        from vm.ingest import context_from, words
        text = words("The door key. The door key; the door's key, a lock and the door key.")
        data = context_from(text, "tiny", size=10, min_count=1)
        self.assertEqual((data["format"], data["name"]), ("aether-context", "tiny"))
        snap = jobs.check_context(data)
        self.assertTrue(snap["names"] and snap["web"])
        self.assertIn("door's", [n for n, _ in snap["names"]])


class VectorConceptTests(unittest.TestCase):
    def test_vectors_group_alike_words_and_missing_go_to_other(self):
        import os, tempfile
        from vm.ingest import concepts_from, load_vectors
        toks = ("the a " * 40 + "cat dog cat dog car bus car bus zzz ").split() * 3
        path = os.path.join(tempfile.mkdtemp(), "v.txt")
        with open(path, "w") as f:
            f.write("4 2\nthe 1 0\na 1 0.1\ncat 0 1\ndog 0.1 1\ncar -1 0\nbus -1 0.1\n")
        v = load_vectors(path)
        grouped = 0
        for seed in range(10):         # k-means starts from a random pick, so not every start separates them
            names, aliases, other = concepts_from(toks, own=2, clusters=2, vectors=v, iterations=8, seed=seed)
            self.assertNotIn("zzz", aliases)           # no vector: left for the catch-all
            if aliases["cat"] == aliases["dog"] and aliases["car"] == aliases["bus"] != aliases["cat"]:
                grouped += 1
        self.assertGreaterEqual(grouped, 4)
