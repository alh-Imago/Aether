"""Can fading be done lazily, with no sweep?  python3 -m examples.lazy_fade

Now: every time a cell fires, each OTHER link in it counts one more miss, and loses 1 strength
at F misses (a sweep over the cell's links). Lazy: the cell keeps one firing counter C, each link
keeps a stamp S (C when it was last used). When a link is next used or read, loss = (C - S - 1) // F.
No sweep, no per-link counter. The check runs both on random traffic and compares strengths.
Wrap: C and S are k bits; a link idle for 2^k firings or more reads as fresher than it is.
"""
import random


def eager(events, links, F, start):
    s = {k: start for k in links}; miss = {k: 0 for k in links}
    for used in events:
        for k in links:
            if k == used or s[k] == 0:
                continue
            miss[k] += 1
            if miss[k] >= F:
                s[k] -= 1; miss[k] = 0
        if used in s and s[used]:
            miss[used] = 0
    return s


def lazy(events, links, F, start, bits=None):
    C = 0; stamp = {k: 0 for k in links}; s = {k: start for k in links}
    mod = (1 << bits) if bits else None
    for used in events:
        C += 1
        if mod: C %= mod
        for k in [used]:
            if s[k]:
                gap = ((C - stamp[k] - 1) % mod) if mod else (C - stamp[k] - 1)
                s[k] = max(0, s[k] - gap // F)
            stamp[k] = C
    # read every link at the end (as the cell would when it next looked)
    for k in links:
        if k != events[-1] and s[k]:
            gap = ((C - stamp[k]) % mod) if mod else (C - stamp[k])
            s[k] = max(0, s[k] - gap // F)
    return s


def main():
    rng = random.Random(1)
    links = list("ABCD")
    for F in (1, 2, 3, 4, 8):
        bad = 0
        for _ in range(2000):
            ev = [rng.choice(links) for _ in range(rng.randint(1, 60))]
            e, l = eager(ev, links, F, 7), lazy(ev, links, F, 7)
            bad += e != l
        print(f"F={F}: exact lazy vs sweep differ in {bad} of 2000 random runs")
    print("counter width, F=2, 500 firings of random traffic, mismatches of 500 runs:")
    for bits in (3, 4, 5, 6, 8):
        bad = 0
        for _ in range(500):
            ev = [rng.choice(links) for _ in range(rng.randint(1, 80))]
            bad += eager(ev, links, 2, 7) != lazy(ev, links, 2, 7, bits)
        print(f"  {bits} bits: {bad}")


if __name__ == "__main__":
    main()
