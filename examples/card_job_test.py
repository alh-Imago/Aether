"""A small self-contained test of jobs and calibration, on the simulator or on the card.

    python3 -m examples.card_job_test                  the simulator
    python3 -m examples.card_job_test --card           the card (finds the Tang), compared with the simulator
    python3 -m examples.card_job_test --card /dev/ttyUSB2 --streams 10 --length 20
    python3 -m examples.card_job_test --card --slow    one packet and one answer at a time (the old way), to compare times

A made-up language, so no text is needed: three "authors" share a 40-word table, and each has its own
favourite successor for every word. A web per author is built from a long text of theirs (vm/ingest.py);
streams are short stretches of their writing, with some random words mixed in.
  1. calibrate on labelled streams (--streams of them per author)
  2. run fresh test streams as a job and check which author each is given to
On the card the same streams are also run on the simulator, and the two are compared: every stream
must get the same scores, the same best and the same unknown tokens. Times are printed so a bigger run
can be planned. Needs the pair board loaded (WATCH=1 build not needed).
"""
import argparse
import random
import time

from vm import jobs
from vm.commands import act
from vm.examples import EXAMPLES
from vm.ingest import names_from, web_from
from vm.session import Session

WORDS = [f"w{i}" for i in range(40)]
AUTHORS = ("Ann", "Bob", "Cy")


def walk(graph, n, rng, noise=0.1):
    out, w = [], rng.choice(WORDS)
    for _ in range(n):
        out.append(w)
        w = rng.choice(WORDS) if rng.random() < noise else rng.choice(graph[w])
    return out


def build(seed=3):
    rng = random.Random(seed)
    graphs = {a: {w: rng.sample(WORDS, 3) for w in WORDS} for a in AUTHORS}
    session = Session()
    act(session, "/example", {"name": "learning link"})
    names = names_from([w for a in AUTHORS for w in walk(graphs[a], 2000, rng)], 200)
    for a in AUTHORS:
        web = web_from(walk(graphs[a], 4000, rng), names, 1, 2)
        jobs.import_context(session, {"format": "aether-context", "version": 1, "name": a,
                                      "names": [[n, v] for n, v in sorted(names.items(), key=lambda kv: kv[1])],
                                      "web": [[x, y, s, l] for (x, y), (s, l) in sorted(web.items())]})
    return session, graphs, rng


def labelled(graphs, rng, per, length, tag):
    return [{"id": f"{a}-{tag}{i}", "truth": a, "tokens": walk(graphs[a], length, rng)}
            for a in AUTHORS for i in range(per)]


def run(card_factory=None, streams=15, length=30, out=print):
    session, graphs, rng = build()
    job = lambda s, i: {"format": "aether-job", "version": 1, "id": i, "context": AUTHORS[0], "streams": s}
    cal = job(labelled(graphs, rng, streams, length, "cal"), "calibration")
    test = job(labelled(graphs, rng, max(5, streams // 2), length, "test"), "test")
    card = card_factory(session) if card_factory else None
    where = "the card" if card else "the simulator"
    t = time.time()
    report = jobs.calibrate(session, [cal], card=card)
    out(f"calibrated on {where}: {report['streams']} streams in {time.time() - t:.1f} s; "
        f"right {report['accuracy_raw']:.0%} as scored, {report['accuracy_adjusted']:.0%} after offsets; "
        + ("no lead reached the target, no clear best will be called" if report["margin"] is None else
           f"clear best needs a lead of {report['margin']} ({report['called']} called, {report['right']} right)"))
    t = time.time()
    reply = jobs.run_job(session, test, card=card)
    took = time.time() - t
    n = len(reply["streams"])
    right = sum(r["scores"][0][0] == s["truth"] for r, s in zip(reply["streams"], test["streams"]))
    called = [(r["best"], s["truth"]) for r, s in zip(reply["streams"], test["streams"]) if r["best"]]
    out(f"test on {where}: {n} streams in {took:.1f} s ({took / n * 1000:.0f} ms a stream); top score right on "
        f"{right} of {n}; clear best called on {len(called)}, right on {sum(a == b for a, b in called)}")
    ok = True
    if card and card.stray:
        out(f"note: {card.stray} stray byte(s) from the board were thrown away at reloads")
    if card:
        saved = session.calibration
        sim = jobs.run_job(session, test)
        bad = [a["id"] for a, b in zip(sim["streams"], reply["streams"])
               if (a["scores"], a["best"], a["unknown"], [p[:2] + p[4:] for p in a["pairs"]]) !=
                  (b["scores"], b["best"], b["unknown"], [p[:2] + p[4:] for p in b["pairs"]])]
        ok = not bad
        out(f"card and simulator agree on {n - len(bad)} of {n} streams" + (f"; differ: {', '.join(bad)}" if bad else "")
            + ("  SAME" if ok else "  DIFFERENT"))
        assert session.calibration == saved
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--card", nargs="?", const="", default=None, metavar="PORT")
    ap.add_argument("--streams", type=int, default=15, help="calibration streams per author")
    ap.add_argument("--length", type=int, default=30, help="words a stream")
    ap.add_argument("--slow", action="store_true", help="one packet and one answer at a time, to compare times")
    args = ap.parse_args()
    factory = None
    if args.card is not None:
        from vm.card import Card
        def factory(s):
            card = Card.open(args.card or None)
            card.pipeline = not args.slow
            return card
    raise SystemExit(0 if run(factory, args.streams, args.length) else 1)


if __name__ == "__main__":
    main()
