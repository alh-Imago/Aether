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


def words(text):
    """Lower-case words of a text (letters and apostrophes), the tokens the rest of this file counts."""
    import re
    return re.findall(r"[a-z]+(?:'[a-z]+)?", text.lower())


def context_from(tokens, name, size=200, window=1, min_count=2, names=None):
    """An aether-context dict (vm/jobs.py) made from tokens: the commonest `size` words and their web.
    With `names` ({word: number}) that table is used as it is, so contexts can share one table."""
    names = names_from(tokens, size) if names is None else names
    web = web_from(tokens, names, window, min_count)
    return {"format": "aether-context", "version": 1, "name": name,
            "names": [[n, v] for n, v in sorted(names.items(), key=lambda kv: kv[1])],
            "web": [[a, b, s, l] for (a, b), (s, l) in sorted(web.items())]}


def main():
    """python3 -m vm.ingest text.txt --name fiction --out fiction.json [--size 200] [--window 1]
    Makes a context file from a plain text file. Only counts are kept; none of the text is."""
    import argparse
    import json
    ap = argparse.ArgumentParser(description=main.__doc__)
    ap.add_argument("text")
    ap.add_argument("--name", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--size", type=int, default=200)
    ap.add_argument("--window", type=int, default=1)
    ap.add_argument("--min-count", type=int, default=2)
    args = ap.parse_args()
    with open(args.text, encoding="utf-8", errors="replace") as f:
        data = context_from(words(f.read()), args.name, args.size, args.window, args.min_count)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    print(f"{args.out}: {len(data['names'])} names, {len(data['web'])} links")


if __name__ == "__main__":
    main()
