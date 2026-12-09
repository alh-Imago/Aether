import unittest
from examples.dump_contextual import word_spans, token_spans, occurrences, reduce


class ContextualVectorTests(unittest.TestCase):
    def test_pieces_map_to_their_words(self):
        text = "The cat's running, Dog."
        spans = word_spans(text)
        self.assertEqual([w for _, _, w in spans], ["the", "cat's", "running", "dog"])
        starts = [s for s, _, _ in spans]; ends = [e for _, e, _ in spans]
        # pieces: "The", " cat's" (leading space folded in), " run", "ning", ",", " Dog", "."
        offs = [(0, 3), (3, 9), (9, 13), (13, 17), (17, 18), (18, 22), (22, 23)]
        got = token_spans(offs, starts, ends)
        self.assertEqual(got, [0, 1, 2, 2, None, 3, None])
        self.assertEqual(occurrences(got), {0: [0], 1: [1], 2: [2, 3], 3: [5]})

    def test_reduce_shape_and_centre(self):
        import numpy as np
        rng = np.random.default_rng(0)
        m = rng.normal(size=(30, 12)) * np.r_[np.full(11, 1.0), 1000.0] + 5
        r = reduce(list(range(30)), m, 4)
        self.assertEqual(r.shape, (30, 4))
        self.assertTrue(abs(r.mean()) < 1e-6)


if __name__ == "__main__":
    unittest.main()
