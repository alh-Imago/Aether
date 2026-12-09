"""Every command the simulator takes, in one place. The web page (vm/server.py) and the command line
(vm/cli.py) both call act(), so a command added here is there in both.
"""
from vm import jobs
from vm.examples import EXAMPLES
from vm.session import Session


RULES_CHANGE = {"/rule", "/delete", "/copy", "/clear", "/resize", "/load", "/example", "/forget"}
CARD_OWN = {"/step", "/run", "/reset", "/watchdog", "/clearerrors"}


def act(session, path, body, card=None):
    """Apply one request, on the simulator or, with a vm.card.Card, on the card. Returns a note or a result.

    With a card the Session still holds the rules, names and web. Changing rules marks the card as needing
    them again (they are sent at the next run); step, run, reset, watchdog and clearerrors go to the board.
    """
    if card is not None and path in CARD_OWN:
        return _on_card(session, path, body, card)
    if card is not None and path == "/job":
        return jobs.run_job(session, body["job"], card=card)
    if card is not None and path == "/calibrate":
        return jobs.calibrate(session, body["jobs"], float(body.get("target", 0.9)), card=card,
                              stranger_offsets=bool(body.get("stranger_offsets")),
                              use_floor=bool(body.get("floor")))
    result = _act(session, path, body)
    if card is not None and path in RULES_CHANGE:
        card.stale = True
    return result


def _on_card(session, path, body, card):
    if path == "/step":
        return card.run(session, limit=1)
    if path == "/run":
        return card.run(session)
    if path == "/reset":
        session.reset()
        card.reset()
    elif path == "/watchdog":
        if body.get("x") not in (None, ""):
            raise ValueError("the card has one watchdog for all its cells, not one per cell")
        ticks = body.get("ticks")
        card.watchdog(int(ticks))     # checked first: the card takes 0 (off) to 3 laps
        session.set_watchdog(ticks)
    elif path == "/clearerrors":
        session.clear_errors()
        card.clear_flags()
    return None


def _act(session, path, body):
    """Apply one request to the simulator. Returns an optional note for the user."""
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
    elif path == "/calibrate":
        return jobs.calibrate(session, body["jobs"], float(body.get("target", 0.9)),
                              stranger_offsets=bool(body.get("stranger_offsets")),
                              use_floor=bool(body.get("floor")))
    elif path == "/uncalibrate":
        session.calibration = None
    elif path == "/related":
        return jobs.related(session, body["context"], body["tokens"], int(body.get("top", 8)))
    elif path == "/job":
        return jobs.run_job(session, body["job"])
    elif path == "/load":
        session.load(body["setup"])
    elif path == "/example":
        session.load(EXAMPLES[body["name"]])
    else:
        raise KeyError(path)
    return None
