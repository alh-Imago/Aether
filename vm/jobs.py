"""Set file formats for Aether: a context file, a job file and the reply to a job.

All three are plain JSON with a "format" and a "version" at the top, so a program (an LLM's helper, a
script, the front end) can write and read them without the page, and a file from a later version is
refused with a clear message instead of being half read.

aether-context   one table of meanings and its web. This is the "initial table" file: auto-filled
                 (vm/ingest.py), loaded, saved, kept in the library and carried between machines.
    {"format": "aether-context", "version": 1, "name": "fiction",
     "names": [["door", 1], ["key", 2]],              # name and the number the cells work with (0..255)
     "web":   [["door", "key", 5, 3]]}                # earlier, later, strength 1..7, lean -8..+7

aether-context version 2 adds, for a context that maps a whole vocabulary onto its concepts:
     "aliases": {"cottage": "~house", ...},           # token (any case) -> a concept in the table
     "other": "~other"                                # where a token with neither a name nor an alias goes
  Tokens may be words or whole numbers (a tokenizer's ids), looked up as text: a name, else an alias, else
  "other", else unknown. Many tokens to one concept is how a 100,000-token vocabulary fits the table's 255.

aether-job       a batch of token streams to be put through the cells against one context.
    {"format": "aether-job", "version": 1, "id": "batch-17",
     "context": "fiction",                            # a name in the library, or a whole context file
     "learn": false,                                  # false: the web is left exactly as it was
     "related": ["door"], "top": 8,                   # optional: what comes just after/before these, in the context
     "edges": ["N1", "W1"],                           # optional: the earlier and the later lane; see below
     "streams": [{"id": "a", "tokens": ["door", "key", "lock"]}]}
A stream may also carry "truth": the stored context it really belongs to. Running a job ignores it (the reply
echoes it); `calibrate` uses it (see calibrate() below).

aether-reply     what came back, one entry per stream, in the same order.
    {"format": "aether-reply", "version": 1, "id": "batch-17", "context": "fiction", "learn": false,
     "streams": [{"id": "a", "tokens": 3, "unknown": [[2, "lock"]],   # position and token with no meaning
                  "pairs": [["door", "key", 5, 3, true]],            # the pairs the cells joined and
                  "scores": [["fiction", -4.1]], "best": "fiction",  # how the context fits, and whether
                  "ticks": 9, "finished": true, "stalled": false,    # it is a clear best (see match())
                  "errors": [], "orphans": []}]}                     # watchdog flags, values left unmatched
Lanes: a pair is two values meeting at a cell, so a stream goes in twice, once as the "earlier" lane
(token 1, 2, 3 ...) and once as the "later" lane one place on (token 2, 3, 4 ...). Each tick the cell sees
one ordered pair. The default lanes are the first two edges that end in the same working cell, earlier
being the one sorting first in N, E, S, W. A stream of one token has no pairs.
An unknown token is dropped from the stream and listed, so the reply says "no known relation" for it
instead of guessing. With learn false every stream starts from the same web and the same cell links, so
the answers do not depend on the order of the streams; with learn true they do, on purpose, and each
stream ends with a save point.
"""
import copy
import random
from statistics import mean

from sim.grid import LEAN_MAX, LEAN_MIN, STRENGTH_MAX

CONTEXT, JOB, REPLY = "aether-context", "aether-job", "aether-reply"
VERSION = 1
READS = {CONTEXT: (1, 2), JOB: (1,), REPLY: (1,)}   # a context with aliases is version 2
MAX_STREAMS, MAX_TOKENS = 500, 5000


def _header(data, kind):
    if not isinstance(data, dict):
        raise ValueError(f"this is not an {kind} file")
    if data.get("format") != kind:
        raise ValueError(f"this is not an {kind} file (it says '{data.get('format')}')")
    if data.get("version") not in READS[kind]:
        raise ValueError(f"{kind} version {data.get('version')} is not one this program reads "
                         f"(it reads {', '.join(map(str, READS[kind]))})")


def _text(value, what):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{what} must be a word")
    return value.strip()


# ---- context files --------------------------------------------------------------------------
def export_context(session, name=None):
    """The current table and web, or a stored context, as an aether-context dict."""
    if name is None or name == session.active:
        snap = session._snap()
        name = session.active if name is None else name
    elif name in session.contexts:
        snap = session.contexts[name]
    else:
        raise ValueError(f"no stored context called '{name}'")
    out = {"format": CONTEXT, "version": 2 if snap.get("aliases") or snap.get("other") else 1, "name": name or "",
           "names": [list(x) for x in snap["names"]], "web": [list(x) for x in snap["web"]]}
    if snap.get("aliases"):
        out["aliases"] = dict(snap["aliases"])
    if snap.get("other"):
        out["other"] = snap["other"]
    return out


def check_context(data):
    """Validate an aether-context dict and return it as the stored shape {'names': ..., 'web': ...}."""
    from vm.session import Session   # circular at import time only
    _header(data, CONTEXT)
    names, web = data.get("names"), data.get("web", [])
    if not isinstance(names, list) or not isinstance(web, list):
        raise ValueError("a context needs a list of names and a list of web links")
    for entry in names:
        if not (isinstance(entry, (list, tuple)) and len(entry) == 2):
            raise ValueError("each name is written [name, number]")
    check = Session()
    check.set_context("\n".join(f"{n} = {v}" for n, v in names))   # the table's own rules: unique, a byte
    known, seen, links = set(check.names.values()), set(), []
    for entry in web:
        if not (isinstance(entry, (list, tuple)) and len(entry) == 4):
            raise ValueError("each web link is written [earlier, later, strength, lean]")
        a, b, strength, lean = entry
        if a not in known or b not in known:
            raise ValueError(f"the link {a} -> {b} uses a name that is not in the table")
        if not all(isinstance(n, int) and not isinstance(n, bool) for n in (strength, lean)):
            raise ValueError(f"the link {a} -> {b} needs whole numbers for strength and lean")
        if not (1 <= strength <= STRENGTH_MAX and LEAN_MIN <= lean <= LEAN_MAX):
            raise ValueError(f"the link {a} -> {b} is out of range (strength 1 to {STRENGTH_MAX}, "
                             f"lean {LEAN_MIN} to {LEAN_MAX})")
        if (a, b) in seen:
            raise ValueError(f"the link {a} -> {b} is in the file twice")
        seen.add((a, b))
        links.append([a, b, strength, lean])
    snap = {"names": [[n, v] for v, n in sorted(check.names.items())], "web": sorted(links)}
    aliases, other = data.get("aliases"), data.get("other")
    if (aliases or other) and data["version"] < 2:
        raise ValueError("aliases and a catch-all concept need an aether-context of version 2")
    if aliases:
        if not isinstance(aliases, dict) or not all(isinstance(k, str) and k.strip() and v in known
                                                    for k, v in aliases.items()):
            raise ValueError("aliases is {token: concept}, and every concept must be in the table")
        snap["aliases"] = {k.strip().lower(): v for k, v in aliases.items()}
    if other:
        if other not in known:
            raise ValueError("the catch-all concept must be a name in the table")
        snap["other"] = other
    return snap


def import_context(session, data, name=None, replace=False):
    """Put an aether-context file in the library. Returns the name it was stored under."""
    snap = check_context(data)
    name = _text(name if name is not None else data.get("name"), "the context's name")
    if name in session.contexts and not replace:
        raise ValueError(f"there is already a stored context called '{name}'")
    if name == session.active:
        raise ValueError(f"'{name}' is the one in use: switch to another context first")
    session.contexts[name] = snap
    return name


# ---- jobs -------------------------------------------------------------------------------------
def _is_token(t):
    """A token is a word or a whole number (a tokenizer's ids are numbers); it is read as text either way."""
    return (isinstance(t, str) and t.strip() != "") or (isinstance(t, int) and not isinstance(t, bool))


def check_job(data):
    _header(data, JOB)
    _text(data.get("id", "job"), "the job's id")
    if not isinstance(data.get("learn", False), bool):
        raise ValueError("learn must be true or false")
    streams = data.get("streams")
    if not isinstance(streams, list) or not streams:
        raise ValueError("a job needs a list of streams")
    if len(streams) > MAX_STREAMS:
        raise ValueError(f"a job holds at most {MAX_STREAMS} streams")
    ids = set()
    for s in streams:
        if not isinstance(s, dict) or not isinstance(s.get("tokens"), list):
            raise ValueError("each stream is {\"id\": ..., \"tokens\": [...]}")
        sid = _text(str(s.get("id", "")), "a stream's id")
        if sid in ids:
            raise ValueError(f"the stream id '{sid}' is used twice")
        ids.add(sid)
        if "truth" in s and not (isinstance(s["truth"], str) and s["truth"].strip()):
            raise ValueError(f"stream '{sid}': truth must be the name of a stored context")
        if not 1 <= len(s["tokens"]) <= MAX_TOKENS:
            raise ValueError(f"stream '{sid}' needs 1 to {MAX_TOKENS} tokens")
        if not all(_is_token(t) for t in s["tokens"]):
            raise ValueError(f"stream '{sid}' has a token that is not a word or a whole number")
    context = data.get("context")
    if not isinstance(context, (str, dict)) or context == "":
        raise ValueError("a job needs a context: a stored name, or a whole context file")
    related = data.get("related", [])
    if not isinstance(related, list) or not all(_is_token(r) for r in related):
        raise ValueError("related is a list of tokens to ask about")
    if not (isinstance(data.get("top", 8), int) and 1 <= data.get("top", 8) <= 50):
        raise ValueError("top is how many related concepts to give each way: 1 to 50")


def _lanes(session):
    """The two edges that end in one cell and that the cell has a pair rule for, earlier lane first (the
    side sorting first in N, E, S, W), or an error saying the grid has no such cell."""
    order = {"N": 0, "E": 1, "S": 2, "W": 3}
    by_cell = {}
    for edge, cell in session.feeds().items():
        by_cell.setdefault(tuple(cell), {}).setdefault(edge[0], []).append(edge)
    for cell in sorted(by_cell):
        for (port, _), _rule in session.grid.rules.get(cell, {}).items():
            if len(port) == 2 and all(side in by_cell[cell] for side in port):
                first, second = sorted(port, key=order.get)
                return [sorted(by_cell[cell][first])[0], sorted(by_cell[cell][second])[0]]
    raise ValueError("this grid has no cell with a pair rule that two inputs end in: set the cells up first, "
                     "or give edges")


def _run_on_card(work, card, edges, known):
    """One stream through the board. The board does not say which pairs met, so the live map is the adjacent
    pairs of the stream. By default the pairs go in as bursts (Card.run_pairs); with card.pipeline False one
    packet and one answer at a time, as before, which is slower and gives the same scores.
    Returns the values sent."""
    work.card_stalled = False
    pairs = list(zip(known, known[1:]))
    work.live_map = set(pairs)
    if card.pipeline:
        number = {n.lower(): v for v, n in work.names.items()}
        note = card.run_pairs(work, edges, [(number[a.lower()], number[b.lower()]) for a, b in pairs])
        work.card_stalled = bool(note)
        return 2 * len(pairs)
    card.stale = True                          # rules again, which also starts the board's links fresh
    sent = 0
    for i, (first, second) in enumerate(pairs):
        work.queue(edges[0], [first])
        work.queue(edges[1], [second])
        note = card.run(work, sync=i == len(pairs) - 1)
        sent += 2
        if note:                               # stalled: the rest of the stream is not sent
            work.card_stalled = True
            work.queues = {}
            break
    return sent


def run_job(session, job, raw=False, card=None):
    """Put every stream of the job through the cells and give back an aether-reply. The session itself is
    not disturbed (the work is done on a copy); with learn true the learned context is also stored back in
    the library under its name and returned in the reply."""
    check_job(job)
    if card is not None and job.get("learn", False):
        raise ValueError("a learning job cannot run on the card: the board does not say which pairs met or what "
                         "they answered, so the web could not be counted. Run it on the simulator, or freeze the web")
    work = copy.deepcopy(session)
    if raw:
        work.calibration = None                # the scores as the model gives them, for calibrate
    context = job["context"]
    if isinstance(context, dict):
        name, snap = _text(context.get("name", "(job)") or "(job)", "the context's name"), check_context(context)
        work.contexts[name] = snap
    else:
        name = context
        if name not in work.contexts:
            raise ValueError(f"no stored context called '{name}'")
        if name == work.active:
            work.contexts[name] = work._snap()
        snap = work.contexts[name]
    work.pending, work.web_missed = {}, {}
    if not job.get("learn", False):
        work.web_commit, work.web_fade = 0, 0   # frozen: nothing the cells count may reach the web that scores them
    work.set_context("\n".join(f"{n} = {v}" for n, v in snap["names"]))
    work.web = {(a, b): [s, l] for a, b, s, l in snap["web"]}
    work.active = name
    edges = job.get("edges") or _lanes(work)
    if not (isinstance(edges, list) and len(edges) == 2 and edges[0] != edges[1]):
        raise ValueError("edges must be two different input names: the earlier lane and the later lane")
    for e in edges:
        work.edge_cell(e)                      # a bad edge name is an error here, not mid-batch
    learn = job.get("learn", False)
    by_name = {n.lower(): n for n in work.names.values()}
    aliases, other = snap.get("aliases", {}), snap.get("other")
    work.aliases, work.other = dict(aliases), other
    if card is not None:
        card.stale = True                      # the rules go in once, at the first stream
    start = (copy.deepcopy(work.grid.links), copy.deepcopy(work.grid.pair_table),
             copy.deepcopy(work.web), copy.deepcopy(work.pending))
    streams = []
    for s in job["streams"]:
        if not learn:
            work.grid.links, work.grid.pair_table, work.web, work.pending = copy.deepcopy(start)
        work.reset()
        work.clear_map()
        work.clear_errors()
        known, unknown, to_other = [], [], 0
        for i, token in enumerate(s["tokens"]):
            key = str(token).strip().lower()
            concept = by_name.get(key) or aliases.get(key)
            if concept is None and other:
                concept, to_other = other, to_other + 1
            if concept is None:
                unknown.append([i, token])
            else:
                known.append(concept)
        before = set(work.web)
        if card is None:
            work.queue(edges[0], known[:-1])
            work.queue(edges[1], known[1:])
            limit = 200 + 40 * len(known)
            t0, spent = work.grid.tick, 0
            while work.busy() and spent < limit:
                work.step()
                spent += 1
            ticks = work.grid.tick - t0
        else:
            ticks = _run_on_card(work, card, edges, known)
        ranked = work.match()
        pairs = [[a, b, *(work.pending.get((a, b)) or work.web.get((a, b)) or (0, 0)), (a, b) in before]
                 for a, b in sorted(work.live_map)]
        entry = {"id": str(s["id"]), **({"truth": s["truth"]} if "truth" in s else {}), "tokens": len(s["tokens"]), "unknown": unknown, **({"to_other": to_other} if other else {}),
                 "pairs": pairs,
                 "scores": [[m["name"], m["score"]] for m in ranked],
                 "best": next((m["name"] for m in ranked if m["best"]), None),
                 "ticks": ticks, "finished": not work.busy() if card is None else not work.queues,
                 "stalled": bool(work.grid.deadlocked) if card is None else bool(work.card_stalled),
                 "errors": [[code, c[0], c[1], d] for t, code, c, d in work.grid.errors],
                 "orphans": work.orphans() if card is None else []}
        if learn:
            work.commit()                      # each stream ends with a save point
        streams.append(entry)
    reply = {"format": REPLY, "version": VERSION, "id": str(job.get("id", "job")), "context": name,
             "learn": learn, "streams": streams}
    if job.get("related"):
        reply["related"] = _related(work.web, by_name, aliases, other, job["related"], job.get("top", 8))
    if learn:
        reply["learned"] = export_context(work, name)
        session.contexts[name] = {k: v for k, v in reply["learned"].items() if k in ("names", "web", "aliases", "other")}
        if session.active == name:
            session.web = {(a, b): [s, l] for a, b, s, l in reply["learned"]["web"]}
    return reply


def related(session, name, tokens, top=8):
    """What the web of a stored context has just after and just before each token (see the job's "related")."""
    if name not in session.contexts:
        raise ValueError(f"no stored context called '{name}'")
    snap = session._snap() if name == session.active else session.contexts[name]
    web = {(a, b): (s, l) for a, b, s, l in snap["web"]}
    by_name = {n.lower(): n for n, _ in snap["names"]}
    return _related(web, by_name, snap.get("aliases", {}), snap.get("other"), tokens, top)


def _related(web, by_name, aliases, other, tokens, top):
    """For each token asked about: its concept, and the concepts the web has coming just after and just before
    it, strongest first, as [concept, strength, lean]."""
    out = {}
    for token in tokens:
        key = str(token).strip().lower()
        concept = by_name.get(key) or aliases.get(key) or other
        if concept is None:
            out[str(token)] = {"concept": None, "after": [], "before": []}
            continue
        order = lambda row: (-row[1], -row[2], row[0])
        after = sorted(([b, s, l] for (a, b), (s, l) in web.items() if a == concept), key=order)[:top]
        before = sorted(([a, s, l] for (a, b), (s, l) in web.items() if b == concept), key=order)[:top]
        out[str(token)] = {"concept": concept, "after": after, "before": before}
    return out


# ---- calibration --------------------------------------------------------------------------------
def holdout(tokens, truth, streams=100, length=60, start=0.0, stop=1.0, seed=7):
    """Labelled streams cut at random from part of a text (from `start` to `stop` of it, as fractions).
    Use text the context was NOT built from, or the scores come out better than they will in use."""
    lo, hi = int(len(tokens) * start), int(len(tokens) * stop)
    if hi - lo <= length:
        raise ValueError(f"the part of the text from {start} to {stop} is only {hi - lo} words: "
                         f"too short for streams of {length}")
    rng = random.Random(seed)
    out = []
    for i in range(streams):
        a = rng.randrange(lo, hi - length)
        out.append({"id": f"{truth}-{i + 1}", "truth": truth, "tokens": tokens[a:a + length]})
    return out


NONE = "none"        # a truth meaning "no stored context": a stream from outside the library


def calibrate(session, job_files, target=0.9, min_called=5, min_streams=20, card=None, stranger_offsets=False, use_floor=False):
    """Learn from labelled held-out streams what a score lead is worth, and store it in the session.

    Every stream of every job needs a "truth" (its own, or the job's): a stored context, or "none" for a stream
    from outside the library (writers no context knows; if a context called "none" is stored, "none" is just that
    context: a catch-all built from many other writers, and a clear best of it means "none of these"). A clear
    best called for a context on a "none" stream is a wrong call,
    so with some of them in, the margin it learns is the one that also holds back on strangers. They are run
    frozen, on the library as it is. Two things come out:
      offsets  how much each context's score is above the average on streams in general; the matcher then
               takes it off, so a web that scores high on everything stops winning by habit. Worked out
               per true class and averaged, so a class with more streams does not skew it.
      margin   the smallest lead (after the offsets) at which at least `target` of the calls at or above
               that lead were right, over at least `min_called` calls. None if no lead got there: then no
               clear best is ever called, which is the honest answer when the contexts cannot be told apart.
    With use_floor and some strangers, a third thing is learned: a floor, the lowest winning score (after the
    offsets) at which a clear best may be called, chosen with the margin to allow the most calls at the target.
    Scores add up over a stream's pairs, so the floor, like the offsets, holds for streams of about the length
    they were calibrated on.
    Returns a report; session.calibration holds what the matcher uses."""
    if not 0 < target <= 1:
        raise ValueError("target is a share between 0 and 1")
    library = sorted(session.contexts)
    if len(library) < 2:
        raise ValueError("calibration needs at least two stored contexts to tell apart")
    rows = []
    for job in job_files:
        check_job(job)
        job = {**job, "learn": False}
        reply = run_job(session, job, raw=True, card=card)
        for stream, sent in zip(reply["streams"], job["streams"]):
            truth = sent.get("truth", job.get("truth"))
            if truth not in session.contexts and truth != NONE:
                raise ValueError(f"stream '{stream['id']}' has no truth that is a stored context "
                                 f"(it says {truth!r}; stored: {', '.join(library)}; or {NONE!r} for a stranger)")
            rows.append(({n: sc for n, sc in stream["scores"]}, truth))
    if len(rows) < min_streams:
        raise ValueError(f"calibration needs at least {min_streams} labelled streams (got {len(rows)})")
    gone = None if NONE in session.contexts else NONE            # the truth that means "nobody we know"
    classes = sorted({t for _, t in rows if t != gone})
    if not classes:
        raise ValueError("calibration needs streams of at least one stored context, not only strangers")
    strangers = sum(t == gone for _, t in rows)
    # with stranger_offsets the strangers count as one more class when each context's average score is taken, so a
    # context that scores high on anything (not only on its own writer) is corrected for that too
    offset_classes = classes + ([gone] if stranger_offsets and strangers else [])
    offsets = {}
    for c in library:
        per_class = [mean(sc[c] - mean(sc.values()) for sc, t in rows if t == k) for k in offset_classes]
        offsets[c] = mean(per_class)

    def call(sc, truth, use):
        ranked = sorted(((v - (offsets[n] if use else 0.0), n) for n, v in sc.items()), reverse=True)
        return ranked[0][0] - ranked[1][0], ranked[0][1] == truth, truth, ranked[0][0]

    raw = [call(sc, t, False) for sc, t in rows]
    adjusted = sorted((call(sc, t, True) for sc, t in rows), key=lambda r: -r[0])
    def search(pool):
        """The smallest lead at which at least `target` of the calls (every stream at or above it) are right."""
        found, right = None, 0
        for i, (lead, ok, _, _) in enumerate(pool):
            right += ok
            tied = i + 1 < len(pool) and pool[i + 1][0] == lead          # a margin takes in every stream at that lead
            if not tied and i + 1 >= min_called and right / (i + 1) >= target:
                found = lead
        return found

    margin, floor = search(adjusted), None
    if strangers and use_floor:
        # a floor on the winning (offset) score as well: try each of a few levels, keep the one that lets the most
        # streams be called at the target. With nothing to gain (strangers no lower than the rest) it stays None.
        tops = sorted(r[3] for r in adjusted)
        best = sum(lead >= margin for lead, _, _, _ in adjusted) if margin is not None else 0
        for q in range(5, 100, 5):
            level = tops[min(len(tops) - 1, len(tops) * q // 100)]
            pool = [r for r in adjusted if r[3] >= level]
            m = search(pool)
            n = 0 if m is None else sum(1 for lead, _, _, _ in pool if lead >= m)
            if n > best:
                best, margin, floor = n, m, level
    called = [(ok, t) for lead, ok, t, top in adjusted
              if margin is not None and lead >= margin and (floor is None or top >= floor)]
    session.calibration = {"offsets": {c: round(o, 3) for c, o in offsets.items()},
                           "margin": None if margin is None else round(margin, 2),
                           "floor": None if floor is None else round(floor, 2),
                           "target": target, "streams": len(rows)}
    known = len(rows) - strangers
    return {"streams": len(rows), "classes": classes,
            "accuracy_raw": sum(ok for _, ok, t, _ in raw if t != gone) / known,
            "accuracy_adjusted": sum(ok for _, ok, t, _ in adjusted if t != gone) / known,
            "margin": session.calibration["margin"], "target": target,
            "called": len(called), "right": sum(ok for ok, _ in called),
            "floor": session.calibration["floor"],
            "strangers": strangers, "strangers_called": sum(t == gone for _, t in called),
            "offsets": session.calibration["offsets"]}
