"""Confidence profile: turns raw statistics of a finding into a calibrated record.

A Calibrator is fitted on windows whose outcome is known (1 = the finding was a true known source, 0 = wrong or a stranger) and gives the share
of times a window with that score has been right.  `profile` packs it, with the other evidence, into one record that a person or an AI can read.
"""
from bisect import bisect_left

LEVELS = (("confident", 0.90), ("likely", 0.70), ("uncertain", 0.40), ("not one of mine", 0.0))


class Calibrator:
    """Monotone (isotonic) map from a score to the observed share right, by pool-adjacent-violators."""

    def fit(self, scores, outcomes, weights=None):
        weights = weights or [1.0] * len(scores)
        pts = sorted(zip(scores, outcomes, weights))
        blocks = []                      # [sum_w, sum_wy, max_score]
        for s, y, w in pts:
            blocks.append([w, w * y, s])
            while len(blocks) > 1 and blocks[-2][1] / blocks[-2][0] >= blocks[-1][1] / blocks[-1][0]:
                b = blocks.pop()
                blocks[-1] = [blocks[-1][0] + b[0], blocks[-1][1] + b[1], b[2]]
        self.top = [b[2] for b in blocks]
        self.p = [b[1] / b[0] for b in blocks]
        return self

    def __call__(self, score):
        i = min(bisect_left(self.top, score), len(self.p) - 1)
        return self.p[i]


def level(p):
    for name, cut in LEVELS:
        if p >= cut:
            return name


def profile(finding, runner_up, gap, coverage, consistency, p, units_agree=None):
    rec = {"finding": finding, "level": level(p), "p_right": round(p, 3), "runner_up": runner_up,
           "gap": round(gap, 2), "coverage": round(coverage, 3), "consistency": round(consistency, 3)}
    if units_agree is not None:
        rec["units_agree"] = units_agree
    if rec["level"] == "not one of mine":
        rec["finding"] = None if p < 0.25 else finding
    return rec
