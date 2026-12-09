import unittest

from vm.scoring import web_score, web_total


class ScoringTests(unittest.TestCase):
    def test_known_pairs_beat_unknown_ones(self):
        web = {("a", "b"): [3, 1], ("b", "c"): [2, 1]}
        self.assertGreater(web_score(web, [("a", "b")], 10), web_score(web, [("c", "a")], 10))

    def test_stronger_pair_scores_higher(self):
        web = {("a", "b"): [5, 1], ("b", "c"): [1, 1]}
        self.assertGreater(web_score(web, [("a", "b")], 10), web_score(web, [("b", "c")], 10))

    def test_a_bigger_web_gets_no_free_points(self):
        small = {("a", "b"): [3, 1]}
        big = dict(small, **{(f"x{i}", f"y{i}"): [3, 1] for i in range(200)})
        self.assertGreater(web_score(small, [("a", "b")], 300), web_score(big, [("a", "b")], 300))
        self.assertGreater(web_total(big), web_total(small))

    def test_empty_stream_scores_zero(self):
        self.assertEqual(web_score({("a", "b"): [1, 0]}, [], 5), 0)


if __name__ == "__main__":
    unittest.main()
