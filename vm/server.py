"""Visual front end for Aether.

From the repo root:  python3 -m vm.server
then open the address it prints. Standard library only; local machine only.
"""
import argparse
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from vm.examples import EXAMPLES
from vm import jobs
from vm.session import Session

PAGE = Path(__file__).with_name("index.html")


def act(session, path, body):
    """Apply one request. Returns an optional note for the user."""
    if path == "/rule":
        removed = session.set_rule(body["cell"], body["scope"], body["rule"])
        if removed:
            return (f"a side is one-input or paired: removed {removed} "
                    "clashing rule(s)")
    elif path == "/delete":
        session.delete_rule(body["cell"], body["scope"], body["port"],
                            body["history"])
    elif path == "/copy":
        session.copy_cell(body["cell"], body["scope"])
    elif path == "/send":
        # check every window first, so a typo does not half-send
        probe = Session(session.grid.width, session.grid.height)
        probe.names = session.names
        for name, values in body["inputs"].items():
            probe.queue(name, values)
        for name, values in body["inputs"].items():
            session.queue(name, values)
    elif path == "/step":
        session.step()
    elif path == "/run":
        if not session.run():
            return "still busy after 1000 ticks: the rules probably loop"
    elif path == "/reset":
        session.reset()
    elif path == "/forget":
        session.forget()
    elif path == "/context":
        session.set_context(body["table"])
        if "fade" in body:
            session.set_web_rules(body["fade"], body["seed"], body.get("commit"), body.get("pair_steer"))
    elif path == "/cellexpire":
        session.set_cell_expire(body["x"], body["y"], body.get("expire"))
    elif path == "/watchdog":
        session.set_watchdog(body.get("ticks"), body.get("x"), body.get("y"))
    elif path == "/clearerrors":
        session.clear_errors()
    elif path == "/store":
        session.store_context(body["name"])
    elif path == "/switch":
        session.switch_context(body["name"])
    elif path == "/best":
        session.switch_to_best()
    elif path == "/dropcontext":
        session.drop_context(body["name"])
    elif path == "/clearmap":
        session.clear_map()
    elif path == "/commit":
        session.commit()
    elif path == "/clear":
        session.clear_rules()
    elif path == "/resize":
        dropped = session.resize(body["width"], body["height"], body["mode"],
                                 body.get("depth"), body.get("expire"), body.get("full"))
        if dropped:
            return f"{dropped} rule(s) did not fit the new setup and were dropped"
    elif path == "/exportcontext":
        return jobs.export_context(session, body.get("name") or None)
    elif path == "/importcontext":
        name = jobs.import_context(session, body["context"], body.get("name") or None, bool(body.get("replace")))
        return f"stored context '{name}'"
    elif path == "/job":
        return jobs.run_job(session, body["job"])
    elif path == "/load":
        session.load(body["setup"])
    elif path == "/example":
        session.load(EXAMPLES[body["name"]])
    else:
        raise KeyError(path)
    return None


def make_server(port=8765, session=None):
    session = session or Session()
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, data, kind="application/json"):
            if not isinstance(data, bytes):
                data = json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def local(self):
            # refuse other web pages that point a name at this machine
            host = self.headers.get("Host", "").split(":")[0]
            return host in ("127.0.0.1", "localhost")

        def do_GET(self):
            if not self.local():
                return self.reply(403, {"error": "local use only"})
            with lock:
                if self.path == "/":
                    self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
                elif self.path == "/state":
                    self.reply(200, {"state": session.state(),
                                     "examples": list(EXAMPLES)})
                elif self.path == "/save":
                    self.reply(200, session.save())
                else:
                    self.reply(404, {"error": "not found"})

        def do_POST(self):
            # a JSON content type cannot be sent cross-site without permission
            if (not self.local()
                    or self.headers.get("Content-Type") != "application/json"):
                return self.reply(403, {"error": "local use only"})
            try:
                length = int(self.headers.get("Content-Length", 0))
                if length > 8_000_000:
                    raise ValueError("request too large")
                body = json.loads(self.rfile.read(length) or b"{}")
                with lock:
                    note = act(session, self.path, body)
                    self.reply(200, {"state": session.state(), "note": note if isinstance(note, str) else None,
                                     "result": None if isinstance(note, str) else note})
            except (ValueError, KeyError, TypeError) as err:
                self.reply(400, {"error": str(err)})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    server = make_server(args.port)
    address = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Aether front end at {address}   (Ctrl-C to stop)")
    if not args.no_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
