"""Score a stream of word pairs against a context's web in a way that does not favour a big web.

The web keeps, for each ordered pair, a strength 1..7 on a log scale of how often it was seen
(vm/ingest.py). Turn that back into a rough count (2 ** (strength - 1)), then score the stream as a
log-likelihood: how likely each pair is out of everything this context has seen. A context with a
bigger web spreads its probability over more pairs, so it gets no free points for size, which was the
flaw of adding up strengths. Pairs the web has never seen cost the same small amount in every context
(scaled by that context's total), so a context is rewarded for the pairs it knows.
"""
from math import log

SMOOTH = 0.1


def web_total(web):
    return sum(2 ** (s - 1) for s, _ in web.values())


def web_score(web, pairs, vocab, total=None):
    """Log-likelihood of `pairs` (a list of (earlier, later)) under `web` (keys are such pairs)."""
    total = web_total(web) if total is None else total
    room = total + SMOOTH * vocab * vocab
    return sum(log(((2 ** (web[p][0] - 1)) if p in web else 0) / room + SMOOTH / room) for p in pairs)
