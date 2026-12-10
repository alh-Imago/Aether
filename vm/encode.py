"""Generic front end: turn raw data into streams of symbols the pair-web engine can use, and pick the settings by test.

Three encoders cover what has come up so far.  Every one is FITTED on training data only and then maps raw items to lists
of small integers (the concepts):

    SymbolEncoder(top)             the data is already a stream of discrete events (API calls, log lines, key codes).
                                   The `top` commonest symbols keep their own number, the rest share one "other".
    BandEncoder(bands)             an item is a record of measurements (hold and gap times of one typed password).  Each
                                   measurement is cut into equal-use bands (quantiles of the training data); the symbol is
                                   (which measurement, which band) and the stream is the measurements in their order.
    WindowEncoder(w, feats, k)     an item is a continuous signal (rows x channels).  It is cut into windows of w rows, each
                                   window is described by features ("both" = mean and spread per channel, "shape" = spread and
                                   size of change only), and the windows of the training data are grouped by k-means into
                                   k shape-symbols.

`webs_from` / `scores` / `evaluate` are the same pair web and log-likelihood score as the text test (strength 1..7 on a
log scale of the count, pairs seen once dropped).  `tune` tries a grid of encoder settings, scores each on a VALIDATION
part of the training data and returns the best, so the settings are chosen by the data and never by looking at the test.
"""
import itertools
import random
from collections import Counter
from math import log2

import numpy as np
from sklearn.cluster import MiniBatchKMeans

from sim.grid import STRENGTH_MAX
from vm.scoring import web_score


class SymbolEncoder:
    def __init__(self, top=None):
        self.top = top

    def fit(self, items):
        c = Counter(s for it in items for s in it)
        keep = [s for s, _ in c.most_common(self.top)] if self.top else list(c)
        self.map = {s: i for i, s in enumerate(keep)}
        self.n = len(keep) + 1
        return self

    def encode(self, item):
        other = self.n - 1
        return [self.map.get(s, other) for s in item]


class BandEncoder:
    def __init__(self, bands=8):
        self.bands = bands

    def fit(self, items):
        X = np.asarray(items, dtype=float)
        self.cuts = [np.quantile(X[:, j], np.linspace(0, 1, self.bands + 1)[1:-1]) for j in range(X.shape[1])]
        self.n = X.shape[1] * self.bands
        return self

    def encode(self, item):
        return [int(np.searchsorted(self.cuts[j], v)) + j * self.bands for j, v in enumerate(item)]


class WindowEncoder:
    def __init__(self, w=20, feats="shape", k=64):
        self.w, self.feats, self.k = w, feats, k

    def _features(self, sig):
        n = len(sig) // self.w
        if n < 1:
            return np.zeros((0, 1))
        win = np.asarray(sig[:n * self.w], dtype=float).reshape(n, self.w, -1)
        sd = win.std(1)
        if self.feats == "both":
            return np.hstack([win.mean(1), sd])
        mag = np.linalg.norm(win, axis=2)
        return np.hstack([sd, np.abs(np.diff(win, axis=1)).mean(1), mag.std(1, keepdims=True), np.abs(np.diff(mag, axis=1)).mean(1, keepdims=True)])

    def fit(self, items):
        F = np.vstack([f for f in (self._features(s) for s in items) if len(f)])
        self.mu, self.sd = F.mean(0), F.std(0) + 1e-9
        self.km = MiniBatchKMeans(self.k, random_state=0, n_init=3, batch_size=4096).fit((F - self.mu) / self.sd)
        self.n = self.k
        return self

    def encode(self, item):
        F = self._features(item)
        return self.km.predict((F - self.mu) / self.sd).tolist() if len(F) else []


def _web(counter, min_count=2):
    return {p: (max(1, min(STRENGTH_MAX, int(log2(n)) + 1)), 0) for p, n in counter.items() if n >= min_count}


def _pairs(stream, keep_repeats):
    return [(a, b) for a, b in zip(stream, stream[1:]) if keep_repeats or a != b]


def webs_from(streams, labels, n, cap=None, keep_repeats=False, seed=0):
    """One web per label from its training streams; `cap` = most streams per label (same for all, so size cannot decide)."""
    by = {}
    for s, l in zip(streams, labels):
        by.setdefault(l, []).append(s)
    rng = random.Random(seed)
    webs = {}
    for l, ss in by.items():
        if cap and len(ss) > cap:
            ss = rng.sample(ss, cap)
        c = Counter()
        for s in ss:
            c.update(_pairs(s, keep_repeats))
        webs[l] = _web(c)
    return webs


def scores(webs, stream, n, keep_repeats=False):
    """Per-pair log-likelihood of the stream under each label's web."""
    pr = _pairs(stream, keep_repeats)
    k = max(1, len(pr))
    return {l: web_score(w, pr, n) / k for l, w in webs.items()}


def evaluate(make, train, test, piece=None, draws=20, cap=None, keep_repeats=False, seed=1):
    """train/test: lists of (label, raw item).  piece: None = whole item, else random runs of that many symbols (draws per item).
    Returns (share right, list of (label, scores))."""
    enc = make().fit([r for _, r in train])
    webs = webs_from([enc.encode(r) for _, r in train], [l for l, _ in train], enc.n, cap, keep_repeats)
    rng = random.Random(seed)
    out = []
    for l, r in test:
        s = enc.encode(r)
        if piece is None:
            cuts = [s]
        elif len(s) <= piece:
            continue
        else:
            cuts = [s[st:st + piece] for st in (rng.randrange(len(s) - piece) for _ in range(draws))]
        for c in cuts:
            out.append((l, scores(webs, c, enc.n, keep_repeats)))
    right = sum(max(sc, key=sc.get) == l for l, sc in out) / max(1, len(out))
    return right, out


def tune(make, grid, train, val, **kw):
    """make(**setting) -> encoder.  Try every setting in `grid` (dict name -> list), fit on `train`, score on `val`.
    Returns (best setting, [(share right on val, setting)])."""
    names = list(grid)
    table = []
    for vals in itertools.product(*(grid[k] for k in names)):
        setting = dict(zip(names, vals))
        acc, _ = evaluate(lambda: make(**setting), train, val, **kw)
        table.append((acc, setting))
    table.sort(key=lambda t: -t[0])
    return table[0][1], table


def _quantile(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(q * len(v)))]


def _auc(pos, neg):
    """Chance that a random `pos` value is above a random `neg` value (ties count half)."""
    s = sorted([(v, 1) for v in pos] + [(v, 0) for v in neg], key=lambda t: t[0])
    rank, i = {}, 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and s[j + 1][0] == s[i][0]:
            j += 1
        rank[s[i][0]] = (i + j) / 2 + 1
        i = j + 1
    r = sum(rank[v] for v in pos)
    return (r - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def strangers(make, train, test, folds, piece=None, draws=10, cap=None, keep_repeats=False, group=1, claim=0.10, seed=1):
    """The "none of these" test.  The classes are dealt into `folds` groups.  For each group S (the strangers) another group C
    (calibration strangers) is also held out; the encoder and webs are built from the remaining KNOWN classes only.  A stream is
    "claimed" when its statistic is at or above the level that only `claim` of the C streams reach, so the level is set without
    ever seeing S.  Two statistics: `best` = the best per-pair score (does it fit anything?) and `margin` = best minus second
    best (does one class stand out?).  `group` > 1 adds that many streams of one class together before scoring (retypes).
    Returns a dict of totals: known called, called right, strangers claimed, and the area under the ROC for known vs stranger."""
    classes = sorted({l for l, _ in train})
    rng = random.Random(seed)
    tot = {s: {"known": [], "str": [], "right": []} for s in ("best", "margin")}
    aucs = {"best": [], "margin": []}
    for k in range(folds):
        S = set(classes[k::folds])
        C = set(classes[(k + 1) % folds::folds]) - S
        known = [c for c in classes if c not in S and c not in C]
        ktrain = [(l, r) for l, r in train if l in known]
        enc = make().fit([r for _, r in ktrain])
        webs = webs_from([enc.encode(r) for _, r in ktrain], [l for l, _ in ktrain], enc.n, cap, keep_repeats)

        def stream_scores(items):
            by = {}
            for l, r in items:
                s = enc.encode(r)
                if piece is None:
                    cuts = [s]
                elif len(s) <= piece:
                    continue
                else:
                    cuts = [s[st:st + piece] for st in (rng.randrange(len(s) - piece) for _ in range(draws))]
                for c in cuts:
                    by.setdefault(l, []).append(scores(webs, c, enc.n, keep_repeats))
            out = []
            for l, lst in by.items():
                rng.shuffle(lst)
                for i in range(0, len(lst) - group + 1, group):
                    out.append((l, {w: sum(x[w] for x in lst[i:i + group]) for w in webs}))
            return out

        def stats(sc):
            v = sorted(sc.values(), reverse=True)
            return {"best": v[0], "margin": v[0] - v[1]}

        calib = [stats(sc) for _, sc in stream_scores([(l, r) for l, r in train if l in C])]
        kn = [(l, sc) for l, sc in stream_scores([(l, r) for l, r in test if l in known])]
        st = [stats(sc) for _, sc in stream_scores([(l, r) for l, r in test if l in S])]
        for name in ("best", "margin"):
            thr = _quantile([c[name] for c in calib], 1 - claim)
            ks = [(l, sc, stats(sc)[name]) for l, sc in kn]
            tot[name]["known"] += [v >= thr for _, _, v in ks]
            tot[name]["right"] += [max(sc, key=sc.get) == l for l, sc, v in ks if v >= thr]
            tot[name]["str"] += [s[name] >= thr for s in st]
            aucs[name].append(_auc([v for _, _, v in ks], [s[name] for s in st]))
    res = {}
    for name in ("best", "margin"):
        t = tot[name]
        res[name] = {"known_called": sum(t["known"]) / len(t["known"]), "called_right": sum(t["right"]) / max(1, len(t["right"])),
                     "strangers_claimed": sum(t["str"]) / len(t["str"]), "auc": sum(aucs[name]) / len(aucs[name])}
    return res
