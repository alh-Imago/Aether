"""Aether on the command line: the same Session and the same commands as the web page.

    python3 -m vm.cli example "running total" + send W2=4,5 + run + show outputs
    python3 -m vm.cli ingest book.txt --name fiction --out fiction.json
    python3 -m vm.cli job batch.json --out reply.json
    python3 -m vm.cli shell                 an interactive prompt on one Session
    python3 -m vm.cli serve                 the web page, driving the very same Session

Commands in one line are separated by " + " and run in order on one Session, so traffic sent by one is there
for the next. Between separate runs the setup, table, web and stored contexts are kept in --session FILE
(default aether_session.json in the current folder); traffic in flight is not. --no-save leaves the file
alone. `call /path '{json}'` reaches any command of vm/commands.py that has no friendly form here, so a new
command added there works at once; `commands` lists the friendly ones.
"""
import argparse
import json
import os
import shlex
import sys

from vm import ingest
from vm.commands import act
from vm.examples import EXAMPLES
from vm.session import Session

DEFAULT_FILE = "aether_session.json"


def _split(words):
    """['a', 'b', '+', 'c'] -> [['a', 'b'], ['c']]"""
    parts, cur = [], []
    for w in words:
        if w == "+":
            parts.append(cur)
            cur = []
        else:
            cur.append(w)
    parts.append(cur)
    return [p for p in parts if p]


def _csv(text):
    return [v for v in text.replace(",", " ").split() if v]


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(f"{self.prog}: {message}")


def parser():
    ap = _Parser(prog="aether", add_help=False)
    sub = ap.add_subparsers(dest="cmd")

    def add(name, *args, **kw):
        p = sub.add_parser(name, add_help=False)
        for a, k in args:
            p.add_argument(*([a] if isinstance(a, str) else a), **k)
        return p

    S = {"type": str}
    add("commands")
    add("examples")
    add("example", ("name", S))
    add("open", ("file", S))
    add("save", ("file", S))
    add("new", ("width", {"type": int}), ("height", {"type": int}),
        ("--mode", {"default": None}), ("--depth", {"type": int}), ("--expire", {"type": int}),
        ("--full", {"default": None}))
    add("rule", ("x", {"type": int}), ("y", {"type": int}),
        ("--scope", {"default": "cell"}), ("--port", {"required": True}), ("--history", {"default": "*"}),
        ("--op", {"default": "pass"}), ("--k", {"default": "0"}), ("--out", {"default": ""}),
        ("--store", {"default": None}), ("--mark", {"default": "own"}),
        ("--swap", {"action": "store_true"}), ("--turn", {"action": "store_true"}),
        ("--link", {"type": int, "default": 0}), ("--fade", {"type": int, "default": 0}))
    add("delete", ("x", {"type": int}), ("y", {"type": int}), ("--scope", {"default": "cell"}),
        ("--port", {"required": True}), ("--history", {"default": "*"}))
    add("copy", ("x", {"type": int}), ("y", {"type": int}), ("--scope", {"default": "row"}))
    add("clear")
    add("send", ("items", {"nargs": "+"}))
    add("step", ("count", {"type": int, "nargs": "?", "default": 1}))
    for name in ("run", "reset", "forget", "best", "clearmap", "commit", "match", "clearerrors"):
        add(name)
    add("table", ("--text", {"default": None}), ("--file", {"default": None}))
    add("webrules", ("--fade", {"type": int}), ("--seed", {"type": int}), ("--commit", {"type": int}),
        ("--steer", {"choices": ["on", "off"]}))
    for name in ("store", "switch", "drop"):
        add(name, ("name", S))
    add("watchdog", ("ticks", S), ("--x", {"type": int}), ("--y", {"type": int}))
    add("cellexpire", ("x", {"type": int}), ("y", {"type": int}), ("expire", {"nargs": "?", "default": ""}))
    add("exportcontext", ("name", {"nargs": "?"}), ("--out", {"default": None}))
    add("importcontext", ("file", S), ("--name", {"default": None}), ("--replace", {"action": "store_true"}))
    add("ingest", ("text", S), ("--name", {"required": True}), ("--out", {"default": None}),
        ("--store", {"action": "store_true"}), ("--size", {"type": int, "default": 200}),
        ("--window", {"type": int, "default": 1}), ("--min-count", {"type": int, "default": 2}))
    add("job", ("file", S), ("--out", {"default": None}))
    add("show", ("sections", {"nargs": "*"}))
    add("call", ("path", S), ("body", {"nargs": "?", "default": "{}"}))
    add("shell")
    add("serve", ("--port", {"type": int, "default": 8765}), ("--no-browser", {"action": "store_true"}))
    return ap


def _read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)


def _table(session):
    return "\n".join(f"{n} = {v}" for v, n in sorted(session.names.items()))


def show(session, section):
    s = session.state()
    if section == "status":
        return (f"{s['width']}x{s['height']} {s['mode']}, tick {s['tick']}, "
                f"{'busy' if s['busy'] else 'idle'}{', STALLED' if s['stalled'] else ''}, "
                f"{s['live_map']} live pairs, {s['unsaved']} unsaved, context {s['active'] or '(none stored)'}")
    if section == "outputs":
        return "\n".join(f"{edge}: " + " ".join(session.label(v) for _, v in vals)
                         for edge, vals in sorted(s["outputs"].items())) or "(no output yet)"
    if section == "names":
        return _table(session) or "(no table)"
    if section == "web":
        return "\n".join(f"{a} -> {b}  strength {st}  lean {ln:+d}"
                         for (a, b), (st, ln) in sorted(session.web.items())) or "(the web is empty)"
    if section in ("library", "contexts"):
        rows = s["contexts"]
        return "\n".join(f"{'*' if m['active'] else ' '} {m['name']:<14} {m['links']:>5} links  "
                         f"{m['shared']} of {s['live_map']} live pairs known  score {m['score']}"
                         f"{'  best' if m['best'] else ''}" for m in rows) or "(nothing stored)"
    if section == "errors":
        names = {1: "held", 2: "orphan"}
        return "\n".join(f"tick {t}: E{c} {names.get(c, '')} cell {x},{y} {d}"
                         for t, c, x, y, d in s["errors"]) or "(no flags)"
    if section == "orphans":
        return "\n".join(f"cell {x},{y} side {side}: {n} unmatched" for x, y, side, n in s["orphans"]) or "(none)"
    if section == "feeds":
        return "\n".join(f"{e} -> cell {c[0]},{c[1]}" for e, c in sorted(s["feeds"].items())) or "(no working inputs)"
    if section == "log":
        return "\n".join(str(x) for x in s["log"]) or "(nothing fired)"
    if section in s:
        return json.dumps(s[section], indent=1)
    raise ValueError(f"no section '{section}': try status outputs names web library errors orphans feeds log, "
                     "or any key of the state")


def run_command(session, words, out=print, as_json=False):
    """Run one command (a list of words). Returns False to leave a shell."""
    a = parser().parse_args(words)
    c = a.cmd
    if c is None:
        raise ValueError("no command: try `commands`")
    note = None
    if c == "commands":
        out("  ".join(sorted(parser()._subparsers._group_actions[0].choices)))
    elif c == "examples":
        out("\n".join(EXAMPLES))
    elif c == "example":
        if a.name not in EXAMPLES:
            raise ValueError(f"no example '{a.name}': try `examples`")
        note = act(session, "/example", {"name": a.name})
    elif c == "open":
        note = act(session, "/load", {"setup": _read_json(a.file)})
    elif c == "save":
        _write_json(a.file, session.save())
        out(f"saved {a.file}")
    elif c == "new":
        note = act(session, "/resize", {"width": a.width, "height": a.height, "mode": a.mode or session.grid.mode,
                                        "depth": a.depth, "expire": a.expire, "full": a.full})
    elif c == "rule":
        outs = a.out.strip().lower()
        rule = {"port": a.port, "history": a.history, "op": a.op,
                "k": "held" if a.k == "held" else (int(a.k) if a.k.lstrip("-").isdigit() else a.k),
                "out": "opposite" if outs == "opposite" else [x for x in outs.upper().replace(",", "")],
                "store": a.store, "mark": a.mark, "swap": a.swap, "turn": a.turn, "link": a.link,
                "fade": a.fade}
        note = act(session, "/rule", {"cell": [a.x, a.y], "scope": a.scope, "rule": rule})
    elif c == "delete":
        note = act(session, "/delete", {"cell": [a.x, a.y], "scope": a.scope, "port": a.port, "history": a.history})
    elif c == "copy":
        note = act(session, "/copy", {"cell": [a.x, a.y], "scope": a.scope})
    elif c == "clear":
        note = act(session, "/clear", {})
    elif c == "send":
        inputs = {}
        for item in a.items:
            edge, eq, values = item.partition("=")
            if not eq or not _csv(values):
                raise ValueError(f"'{item}': write it as EDGE=value,value (for example W2=4,5)")
            inputs.setdefault(edge, []).extend(_csv(values))
        note = act(session, "/send", {"inputs": inputs})
    elif c == "step":
        for _ in range(max(1, a.count)):
            act(session, "/step", {})
    elif c in ("run", "reset", "forget", "best", "clearmap", "commit", "clearerrors"):
        note = act(session, "/" + c, {})
        if c == "run" and note is None:
            out(show(session, "status"))
    elif c == "match":
        out(show(session, "library"))
    elif c == "table":
        if (a.text is None) == (a.file is None):
            raise ValueError("give the table as --text 'door = 9, key = 4' or --file table.txt")
        text = a.text if a.text is not None else open(a.file, encoding="utf-8").read()
        note = act(session, "/context", {"table": text})
    elif c == "webrules":
        note = act(session, "/webrules", {
            "fade": session.web_fade if a.fade is None else a.fade,
            "seed": session.seed_cap if a.seed is None else a.seed,
            "commit": a.commit, "pair_steer": None if a.steer is None else a.steer == "on"})
    elif c in ("store", "switch", "drop"):
        note = act(session, {"store": "/store", "switch": "/switch", "drop": "/dropcontext"}[c], {"name": a.name})
    elif c == "watchdog":
        note = act(session, "/watchdog", {"ticks": a.ticks, "x": a.x, "y": a.y})
    elif c == "cellexpire":
        note = act(session, "/cellexpire", {"x": a.x, "y": a.y, "expire": a.expire})
    elif c == "exportcontext":
        data = act(session, "/exportcontext", {"name": a.name})
        if a.out:
            _write_json(a.out, data)
            out(f"saved {a.out}: {len(data['names'])} names, {len(data['web'])} links")
        else:
            out(json.dumps(data, indent=1))
    elif c == "importcontext":
        note = act(session, "/importcontext", {"context": _read_json(a.file), "name": a.name, "replace": a.replace})
    elif c == "ingest":
        with open(a.text, encoding="utf-8", errors="replace") as f:
            data = ingest.context_from(ingest.words(f.read()), a.name, a.size, a.window, a.min_count)
        if a.out:
            _write_json(a.out, data)
            out(f"saved {a.out}: {len(data['names'])} names, {len(data['web'])} links")
        if a.store or not a.out:
            note = act(session, "/importcontext", {"context": data, "replace": True})
    elif c == "job":
        reply = act(session, "/job", {"job": _read_json(a.file)})
        if a.out:
            _write_json(a.out, reply)
            right = sum(1 for s in reply["streams"] if s["finished"] and not s["stalled"])
            out(f"job {reply['id']}: {len(reply['streams'])} stream(s), {right} finished clean; reply saved as {a.out}")
        else:
            out(json.dumps(reply, indent=1))
    elif c == "show":
        for section in a.sections or ["status"]:
            out(show(session, section))
    elif c == "call":
        result = act(session, a.path, json.loads(a.body))
        note = result if isinstance(result, str) else None
        if isinstance(result, dict):
            out(json.dumps(result, indent=1))
    elif c == "shell":
        return shell(session, out)
    elif c == "serve":
        from vm.server import make_server
        import webbrowser
        server = make_server(a.port, session)
        address = f"http://127.0.0.1:{server.server_address[1]}/"
        out(f"Aether front end at {address} on this same Session   (Ctrl-C to stop)")
        if not a.no_browser:
            webbrowser.open(address)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            out("")
    if note:
        out(note)
    return True


def shell(session, out=print):
    out("aether shell: `commands` lists them, `quit` leaves. Commands joined by + run in turn.")
    while True:
        try:
            line = input("aether> ")
        except EOFError:
            return True
        if line.strip() in ("quit", "exit"):
            return True
        try:
            for part in _split(shlex.split(line)):
                run_command(session, part, out)
        except (ValueError, KeyError, TypeError, OSError, json.JSONDecodeError) as err:
            out(f"error: {err}")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 usage="python3 -m vm.cli [--session FILE] [--no-save] COMMAND ... [+ COMMAND ...]")
    ap.add_argument("--session", default=DEFAULT_FILE)
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("rest", nargs=argparse.REMAINDER)
    args = ap.parse_args(argv)
    session = Session()
    if os.path.exists(args.session):
        try:
            session.load(_read_json(args.session))
        except (ValueError, KeyError, OSError, json.JSONDecodeError) as err:
            print(f"error: cannot read {args.session}: {err}", file=sys.stderr)
            return 2
    if not args.rest:
        ap.print_help()
        return 0
    status = 0
    try:
        for part in _split(args.rest):
            run_command(session, part)
    except (ValueError, KeyError, TypeError, OSError, json.JSONDecodeError) as err:
        print(f"error: {err}", file=sys.stderr)
        status = 1
    if not args.no_save:
        try:
            _write_json(args.session, session.save())
        except OSError as err:
            print(f"error: cannot save {args.session}: {err}", file=sys.stderr)
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
