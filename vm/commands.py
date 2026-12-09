"""Every command the simulator takes, in one place. The web page (vm/server.py) and the command line
(vm/cli.py) both call act(), so a command added here is there in both.
"""
from vm import jobs
from vm.examples import EXAMPLES
from vm.session import Session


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
    elif path == "/webrules":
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
