import numpy as np

from vm.encode import BandEncoder, SymbolEncoder, WindowEncoder, evaluate, tune


def test_symbol_encoder_groups_rare():
    e = SymbolEncoder(top=2).fit([["a", "a", "b", "c"], ["a", "b"]])
    assert e.n == 3 and e.encode(["a", "c", "z"])[1:] == [2, 2]


def test_band_encoder_uses_every_band():
    X = np.arange(100, dtype=float).reshape(50, 2)
    e = BandEncoder(5).fit(X)
    assert e.n == 10 and sorted(set(e.encode(X[0]) + e.encode(X[49]))) == [0, 4, 5, 9]


def test_window_encoder_splits_two_signals_and_evaluates():
    rng = np.random.default_rng(0)
    quiet = lambda: rng.normal(0, 0.1, (400, 3))
    shaky = lambda: rng.normal(0, 2.0, (400, 3))
    train = [("q", quiet()) for _ in range(4)] + [("s", shaky()) for _ in range(4)]
    test = [("q", quiet()), ("s", shaky())]
    acc, _ = evaluate(lambda: WindowEncoder(w=10, feats="shape", k=4), train, test, piece=10, draws=5, keep_repeats=True)
    assert acc > 0.9
    best, table = tune(WindowEncoder, {"k": [2, 4]}, train, test, piece=10, draws=3, keep_repeats=True)
    assert best["k"] in (2, 4) and len(table) == 2
