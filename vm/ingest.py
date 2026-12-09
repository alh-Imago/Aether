"""Fill the table of meanings and the web from text, instead of waiting for the cells to learn it.

names_from(tokens, size)      the most common tokens become the table (number 1.. for each, 8 bits so
                              at most 255); everything else is dropped by the caller or mapped to "#n".
web_from(tokens, names, window)
                              for every token and the ones up to `window` places after it, count the
                              ordered pair (earlier, later). Strength 1..7 comes from how often the pair
                              occurred (log scale); lean -8..+7 from which order is the commoner one
                              (pair a-then-b against b-then-a), so the web holds direction, not just company.
The result is {(a, b): [strength, lean]}, the same shape as Session.web, and `table_text` gives the
text the Context box takes. Nothing here runs the cells; it is the fast way to give a web a start.
"""
from collections import Counter
from math import log2

from sim.grid import LEAN_MAX, LEAN_MIN, STRENGTH_MAX


def names_from(tokens, size=200):
    if not 1 <= size <= 255:
        raise ValueError("a table holds 1 to 255 meanings (8-bit values)")
    common = [t for t, _ in Counter(tokens).most_common(size)]
    return {t: i + 1 for i, t in enumerate(sorted(common))}


def table_text(names):
    return "\n".join(f"{name} = {number}" for name, number in sorted(names.items(), key=lambda kv: kv[1]))


def web_from(tokens, names, window=1, min_count=2):
    if window < 1:
        raise ValueError("window must be at least 1")
    seen = Counter()
    kept = [t for t in tokens if t in names]
    for i, a in enumerate(kept):
        for b in kept[i + 1:i + 1 + window]:
            if a != b:
                seen[(a, b)] += 1
    web = {}
    for (a, b), n in seen.items():
        if n < min_count:
            continue
        back = seen.get((b, a), 0)
        strength = max(1, min(STRENGTH_MAX, int(log2(n)) + 1))
        lean = max(LEAN_MIN, min(LEAN_MAX, round(8 * (n - back) / (n + back)) - (1 if n < back else 0)))
        web[(a, b)] = [strength, lean]
    return web
