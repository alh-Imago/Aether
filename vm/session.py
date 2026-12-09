"""State behind the visual front end. All behaviour comes from sim.Grid."""
from host.aether_host import pair_config
from sim import Grid, PORTS, ANY, START, MODES
from vm.scoring import web_score
from sim.grid import sign, turning, STEP, OPPOSITE, LEAN_MIN, LEAN_MAX, STRENGTH_MAX, FADE_MAX

MAX_SIDE = 12
MAX_DEPTH = 64
MAX_EXPIRE = 255
MATCH_MARGIN = 2.0   # log-likelihood lead (about 7 to 1) a context needs to be called the clear best
PAIRS = tuple(a + b for a in PORTS for b in PORTS if a != b)
LOG_KEPT = 200
OUT_KEPT = 50
HISTORY_KEPT = 100


class Session:
    def __init__(self, width=4, height=4, mode="path", depth=16, expire=0, when_full="wait"):
        self.watchdog = 0   # grid-wide watchdog ticks, 0 = off
        self.new(width, height, mode, depth, expire, when_full)

    # ---- setup ------------------------------------------------------------
    def new(self, width, height, mode, depth=None, expire=None, when_full=None):
        width, height = int(width), int(height)
        if not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE):
            raise ValueError(f"sides must be 1 to {MAX_SIDE}")
        if depth is None:
            depth = self.grid.depth
        depth = int(depth)
        if not 1 <= depth <= MAX_DEPTH:
            raise ValueError(f"queue depth must be 1 to {MAX_DEPTH}")
        if expire is None:
            expire = self.grid.expire
        expire = _number(expire)
        if not 0 <= expire <= MAX_EXPIRE:
            raise ValueError(f"expire must be 0 (never) to {MAX_EXPIRE}")
        if when_full is None:
            when_full = self.grid.when_full
        if when_full not in ("wait", "drop"):
            raise ValueError("when a queue is full: wait or drop")
        self.grid = Grid(width, height, mode, depth, expire, when_full, watchdog=self.watchdog, scan=True)
        self.grid.prior = self._prior
        self.history = []  # what the linked rules did; survives reset
        # The context: one name per number, and the web of links the cells have
        # found between meanings. The web is keyed by name (an unnamed number is
        # '#12'), so it survives a change of table and wakes up if the names return.
        self.__dict__.setdefault("names", {})   # number -> name
        self.__dict__.setdefault("web", {})     # (first, second) -> [strength, lean]
        self.__dict__.setdefault("contexts", {})     # name -> {"names": [[name, number]], "web": [[a, b, s, l]]}
        self.__dict__.setdefault("active", None)     # the stored context this one belongs to
        self.__dict__.setdefault("live_map", set())  # the pairs seen in the traffic so far
        # What calibrate learned: {"offsets": {context: score taken off}, "margin": lead needed (None: never
        # call a clear best), "target": share right at that lead, "streams": how many it learned from}
        self.__dict__.setdefault("calibration", None)
        self.__dict__.setdefault("aliases", {})      # token -> concept, for contexts that map a whole vocabulary
        self.__dict__.setdefault("other", None)      # the concept a token with no meaning of its own goes to
        self.__dict__.setdefault("pair_steer", False)  # steer by the pair's own link, not the route's
        self.__dict__.setdefault("pending", {})      # the live tally: what the cells are finding now
        self.__dict__.setdefault("web_commit", 3)    # a pair is saved to the web once it reaches this strength (0 = only by hand)
        self.__dict__.setdefault("web_missed", {})   # (first, second) -> joins since it was last used
        self.__dict__.setdefault("web_fade", 0)      # 0 = the web never fades
        self.__dict__.setdefault("seed_cap", STRENGTH_MAX)  # most strength a seeded link may start with
        self.reset()

    def label(self, value):
        return self.names.get(value, f"#{value}")

    def set_context(self, text):
        """Replace the table from lines of 'name = number'. The web is kept, and
        whatever the cells have found so far is saved to it first."""
        self.commit()
        names, used = {}, set()
        for line in text.replace(",", "\n").splitlines():
            line = line.strip()
            if not line:
                continue
            word, _, number = line.replace("=", " ").rpartition(" ")
            word = word.strip()
            if not word or not number:
                raise ValueError(f"'{line}': write it as name = number")
            if word.lstrip("-").isdigit():
                raise ValueError(f"'{word}' is a number, not a name")
            value = _signed_byte(number)
            if value in names:
                raise ValueError(f"{number} already means '{names[value]}': one name per number")
            if word.lower() in used:
                raise ValueError(f"the name '{word}' is used twice")
            names[value] = word
            used.add(word.lower())
        self.names = names

    def _prior(self, cell, key, first, value):
        """A cell meeting a pair the web already knows starts its link from the web."""
        entry = self.web.get((self.label(first), self.label(value)))
        return None if entry is None else (min(entry[0], self.seed_cap), entry[1])

    def set_web_rules(self, fade, seed, commit=None, pair_steer=None):
        fade, seed = int(fade), int(seed)
        if commit is not None and not 0 <= int(commit) <= STRENGTH_MAX:
            raise ValueError(f"save-to-web strength must be 0 (by hand only) to {STRENGTH_MAX}")
        if not 0 <= fade <= FADE_MAX:
            raise ValueError(f"web fading must be 0 (off) to {FADE_MAX}")
        if not 0 <= seed <= STRENGTH_MAX:
            raise ValueError(f"seed strength must be 0 to {STRENGTH_MAX}")
        self.web_fade, self.seed_cap = fade, seed
        if commit is not None:
            self.web_commit = int(commit)
        if pair_steer is not None:
            self.pair_steer = bool(pair_steer)

    # ---- stored contexts and the matcher --------------------------------
    def _snap(self):
        self.commit()
        snap = {"names": [[n, v] for v, n in sorted(self.names.items())],
                "web": [[a, b, s, l] for (a, b), (s, l) in sorted(self.web.items())]}
        if self.aliases:
            snap["aliases"] = dict(self.aliases)
        if self.other:
            snap["other"] = self.other
        return snap

    def store_context(self, name):
        """Keep the current table and web in the library under a name."""
        name = name.strip()
        if not name:
            raise ValueError("give the context a name")
        self.contexts[name] = self._snap()
        self.active = name

    def drop_context(self, name):
        if name not in self.contexts:
            raise ValueError(f"no stored context called '{name}'")
        del self.contexts[name]
        if self.active == name:
            self.active = None

    def switch_context(self, name):
        """Swap in a stored table and web. What was learned stays with the
        context it was learned in."""
        if name not in self.contexts:
            raise ValueError(f"no stored context called '{name}'")
        if self.active is None and (self.names or self.web or self.pending):
            raise ValueError("store the current context first: give it a name and press Store")
        if self.active is not None:
            self.contexts[self.active] = self._snap()
        snap = self.contexts[name]
        self.pending, self.web_missed = {}, {}
        self.set_context("\n".join(f"{n} = {v}" for n, v in snap["names"]))
        self.web = {(a, b): [s, l] for a, b, s, l in snap["web"]}
        self.aliases, self.other = dict(snap.get("aliases", {})), snap.get("other")
        self.active = name

    def clear_map(self):
        self.live_map = set()

    def match(self):
        """Rank the stored contexts by how well their webs explain the pairs seen so far (the live
        map). The score is a log-likelihood from the web's strengths (vm/scoring.py), so a bigger
        web gets no free points. `shared` and `union` are still counted for display. A context is
        the clear best only if it holds at least one live pair and beats the runner-up by
        MATCH_MARGIN (about 7 to 1); otherwise nothing is called best.
        After `calibrate` (vm/jobs.py) each context's offset is taken off its score, so a web that scores
        high on everything stops winning by habit, and the lead needed comes from held-out streams
        instead of the fixed MATCH_MARGIN. A calibration made with strangers may also hold a floor: the
        winning score must reach it too."""
        cal = self.calibration or {}
        offsets = cal.get("offsets", {})
        margin = cal["margin"] if "margin" in cal else MATCH_MARGIN
        floor = cal.get("floor")
        live, ranked = sorted(self.live_map), []
        for name, snap in self.contexts.items():
            if name == self.active:
                web, vocab = {k: list(v) for k, v in self.web.items()}, len(self.names)
            else:
                web = {(a, b): [st, ln] for a, b, st, ln in snap["web"]}
                vocab = len(snap["names"])
            keys = set(web)
            ranked.append({"name": name, "links": len(keys), "shared": len(set(live) & keys),
                           "union": len(set(live) | keys), "active": name == self.active,
                           "score": round(web_score(web, live, max(vocab, 2)) - offsets.get(name, 0.0), 2)})
        ranked.sort(key=lambda m: (-m["score"], m["name"]))
        for i, m in enumerate(ranked):
            m["best"] = (i == 0 and m["shared"] > 0 and margin is not None and
                         (floor is None or m["score"] >= floor) and
                         (len(ranked) == 1 or m["score"] - ranked[1]["score"] >= margin))
        return ranked

    def switch_to_best(self):
        best = [m for m in self.match() if m["best"]]
        if not best:
            raise ValueError("no clear best match yet: the live map is empty or two contexts tie")
        if not best[0]["active"]:
            self.switch_context(best[0]["name"])

    def _count(self, cell, route, first, value, result):
        """Called by the grid as two values meet at a learning cell: count the pair
        in the live tally (web fade, save point and live map included) and say what
        its own link was before and after."""
        key = (self.label(first), self.label(value))
        before = tuple(self.pending.get(key) or self.web.get(key) or (0, 0))
        lean = before[1] + (0 if result is None else sign(result))
        self.pending[key] = [min(STRENGTH_MAX, before[0] + 1),
                             max(LEAN_MIN, min(LEAN_MAX, lean))]
        self.live_map.add(key)
        if self.web_fade:
            self._fade_web(key)
        if self.web_commit and self.pending[key][0] >= self.web_commit:
            self._publish(key)   # a save point reached: no need to be watching
        return before, tuple(self.pending[key])

    def _publish(self, key):
        self.web[key] = list(self.pending[key])

    def commit(self):
        """A set point: save everything the cells have found so far to the web."""
        changed = 0
        for key in self.pending:
            if self.web.get(key) != self.pending[key]:
                changed += 1
            self._publish(key)
        return changed

    def unsaved(self):
        return sum(1 for k, v in self.pending.items() if self.web.get(k) != v)

    def _dormant(self, key):
        return any(not x.startswith("#") and x not in self.names.values() for x in key)

    def _fade_web(self, used):
        """Links not used for F other joins lose 1 strength, and at 0 they are forgotten.
        A link waiting for its name to return is not used, so it does not fade.
        The loss shows in the web at the next save point; forgetting is at once."""
        for k in set(self.web) | set(self.pending):
            if k == used or self._dormant(k):
                self.web_missed[k] = 0
                continue
            missed = self.web_missed.get(k, 0) + 1
            if missed >= self.web_fade:
                missed = 0
                now = self.pending.get(k) or list(self.web[k])
                now[0] -= 1
                if now[0] <= 0:
                    self.pending.pop(k, None)
                    self.web.pop(k, None)
                    self.web_missed.pop(k, None)
                    continue
                self.pending[k] = now
            self.web_missed[k] = missed

    def web_list(self):
        listed = []
        for (a, b) in sorted(set(self.web) | set(self.pending)):
            saved = self.web.get((a, b))
            live = self.pending.get((a, b))
            strength, lean = saved or live
            listed.append({"a": a, "b": b, "strength": strength, "lean": lean,
                           "saved": saved is not None,
                           "live": None if live is None else live[0],
                           "dormant": self._dormant((a, b))})
        return listed

    def set_cell_expire(self, x, y, expire):
        """Give one cell its own expiry instead of the grid-wide one; empty puts it back."""
        x, y = _number(x), _number(y)
        if not (0 <= x < self.grid.width and 0 <= y < self.grid.height):
            raise ValueError(f"no cell {x},{y}")
        if expire in (None, ""):
            self.grid.cell_expire.pop((x, y), None)
            return
        expire = _number(expire)
        if not 0 <= expire <= MAX_EXPIRE:
            raise ValueError(f"expire must be 0 (never) to {MAX_EXPIRE}")
        self.grid.cell_expire[(x, y)] = expire

    def set_watchdog(self, ticks, x=None, y=None):
        """Watchdog time in ticks: how long a cell may have a value held for it and take nothing
        before it raises an error flag. 0 is off. With x and y it is that cell's own number; an
        empty ticks puts the cell back on the grid-wide number."""
        if x in (None, ""):
            ticks = _number(ticks)
            if not 0 <= ticks <= MAX_EXPIRE:
                raise ValueError(f"watchdog must be 0 (off) to {MAX_EXPIRE}")
            self.watchdog = self.grid.watchdog = ticks
            return
        x, y = _number(x), _number(y)
        if not (0 <= x < self.grid.width and 0 <= y < self.grid.height):
            raise ValueError(f"no cell {x},{y}")
        if ticks in (None, ""):
            self.grid.cell_watchdog.pop((x, y), None)
            return
        ticks = _number(ticks)
        if not 0 <= ticks <= MAX_EXPIRE:
            raise ValueError(f"watchdog must be 0 (off) to {MAX_EXPIRE}")
        self.grid.cell_watchdog[(x, y)] = ticks

    def clear_errors(self):
        self.grid.errors.clear()

    def orphans(self):
        """Values still queued with no partner (code E_ORPHAN), as [x, y, side, count, partner sides]."""
        out = []
        for (x, y), queues in sorted(self.grid.waiting.items()):
            for side, q in sorted(queues.items()):
                out.append([x, y, side, len(q)])
        return out

    def resize(self, width, height, mode, depth=None, expire=None, when_full=None):
        """New size or mode, keeping the rules that still make sense."""
        old, learned, own_expiry = self.grid.rules, self.grid.links, self.grid.cell_expire
        own_dog = self.grid.cell_watchdog
        self.new(width, height, mode, depth, expire, when_full)
        self.grid.cell_watchdog = {c: n for c, n in own_dog.items()
                                   if c[0] < self.grid.width and c[1] < self.grid.height}
        self.grid.cell_expire = {c: n for c, n in own_expiry.items()
                                 if c[0] < self.grid.width and c[1] < self.grid.height}
        dropped = 0
        for cell, table in old.items():
            for (port, history), r in table.items():
                try:
                    self.grid.set_rule(cell, port, history, r.op, r.k, r.out,
                                       r.store, r.mark, r.swap, r.turn, r.link,
                                       r.fade)
                    key = (cell, (port, history))
                    if key in learned:
                        self.grid.links[key] = learned[key]
                except ValueError:
                    dropped += 1
        return dropped

    def reset(self):
        """Clear traffic, held bytes and windows. Rules and links stay."""
        self.grid.reset(keep_links=True)
        self.queues = {}   # edge name -> values still to go in
        self.outputs = {}  # edge name -> [[tick, value]]
        self.seen_outputs = 0
        self.seen_events = 0

    def forget(self):
        """Forget every learned link."""
        self.grid.links = {}
        self.grid.pair_table = {}
        self.grid.slot_clashes = self.grid.slot_lost = 0
        self.history = []
        self.web = {}
        self.web_missed = {}
        self.pending = {}
        self.live_map = set()

    def clear_rules(self):
        self.grid.rules = {}
        self.forget()
        self.reset()

    # ---- rules --------------------------------------------------------------
    def _targets(self, cell, scope):
        x, y = cell
        w, h = self.grid.width, self.grid.height
        if scope == "cell":
            return [(x, y)]
        if scope == "row":
            return [(i, y) for i in range(w)]
        if scope == "column":
            return [(x, j) for j in range(h)]
        if scope == "all":
            return [(i, j) for j in range(h) for i in range(w)]
        raise ValueError("scope must be cell, row, column or all")

    def set_rule(self, cell, scope, rule):
        """Set a rule on a side or an ordered pair of sides.

        port "*" means all four single sides, "**" all twelve pairs. A side is
        one-input or paired, so rules that clash are removed first. Returns how
        many were removed.
        """
        k = rule.get("k", 0)
        store = rule.get("store")
        k = k if k == "held" else _byte(k)
        if store not in (None, "in", "out"):
            store = _byte(store)
        link = _number(rule.get("link", 0))
        fade = _number(rule.get("fade", 0)) if link else 0
        ports = {"*": PORTS, "**": PAIRS}.get(rule["port"], (rule["port"],))
        self.grid._check_cell(tuple(cell))
        args = [(port, rule.get("history", ANY), rule.get("op", "pass"), k,
                 rule.get("out", ()), store, rule.get("mark", "own"),
                 bool(rule.get("swap", False)), bool(rule.get("turn", False)), link, fade)
                for port in ports]
        scratch = Grid(1, 1, self.grid.mode)
        for a in args:
            scratch.set_rule((0, 0), *a)   # refuse a bad rule before removing any
        pair = len(ports[0]) == 2
        sides = set("".join(ports))
        removed = 0
        for target in self._targets(cell, scope):
            table = self.grid.rules.get(target, {})
            for key in [key for key in table
                        if (len(key[0]) == 2) != pair and sides & set(key[0])]:
                del table[key]
                self.grid.links.pop((target, key), None)
                removed += 1
            for a in args:
                self.grid.set_rule(target, *a)
            self.grid.waiting.pop(target, None)
        return removed

    def delete_rule(self, cell, scope, port, history):
        for target in self._targets(cell, scope):
            table = self.grid.rules.get(target, {})
            table.pop((port, history), None)
            self.grid.links.pop((target, (port, history)), None)
            if not table:
                self.grid.rules.pop(target, None)
            self.grid.waiting.pop(target, None)

    def copy_cell(self, cell, scope):
        """Give every cell in the scope exactly this cell's rules."""
        table = dict(self.grid.rules.get(tuple(cell), {}))
        for target in self._targets(cell, scope):
            if target != tuple(cell):   # copies learn for themselves
                for key in [k for k in self.grid.links if k[0] == target]:
                    del self.grid.links[key]
            if table:
                self.grid.rules[target] = dict(table)
            else:
                self.grid.rules.pop(target, None)
            self.grid.waiting.pop(target, None)

    # ---- edges --------------------------------------------------------------
    def edge_names(self):
        w, h = self.grid.width, self.grid.height
        return ([f"N{x}" for x in range(w)] + [f"E{y}" for y in range(h)]
                + [f"S{x}" for x in range(w)] + [f"W{y}" for y in range(h)])

    def edge_cell(self, name):
        if name not in self.edge_names():
            raise ValueError(f"no edge called {name}")
        side, i = name[0], int(name[1:])
        return {"N": (i, 0), "E": (self.grid.width - 1, i),
                "S": (i, self.grid.height - 1), "W": (0, i)}[side], side

    def feeds(self):
        """Which cell each edge input ends up working in: {edge: [x, y]}.

        Follows plain wires (pass to one side, nothing else) to the first cell
        that does something more. Inputs that only cross the grid, or reach a
        side with no rule, are left out.
        """
        found = {}
        for name in self.edge_names():
            cell, side = self.edge_cell(name)
            seen = set()
            while (cell, side) not in seen:
                seen.add((cell, side))
                table = self.grid.rules.get(cell, {})
                paired = any(len(port) == 2 and side in port for port, _ in table)
                single = [(h, r) for (port, h), r in table.items() if port == side]
                if not paired and not single:
                    break
                out = _wire(side, single) if not paired else None
                if out is None:
                    found[name] = list(cell)
                    break
                x, y = cell[0] + STEP[out][0], cell[1] + STEP[out][1]
                if not (0 <= x < self.grid.width and 0 <= y < self.grid.height):
                    break
                cell, side = (x, y), OPPOSITE[out]
        return found

    def queue(self, name, values):
        """Add values to an edge's input; one goes in per tick."""
        self.edge_cell(name)
        by_name = {n.lower(): k for k, n in self.names.items()}
        values = [_signed_byte(by_name.get(str(v).strip().lower(), v)) for v in values]
        if values:
            self.queues.setdefault(name, []).extend(values)

    # ---- running --------------------------------------------------------------
    def busy(self):
        return bool((self.grid.pending and (not self.grid.deadlocked or self.grid.scan_pending())) or self.queues)

    def step(self):
        if not self.busy():
            return
        for name in self.edge_names():
            if name in self.queues:
                cell, port = self.edge_cell(name)
                self.grid.inject(cell, port, self.queues[name].pop(0))
                if not self.queues[name]:
                    del self.queues[name]
        self.grid.prior = self._prior   # load() swaps the session's guts
        self.grid.pair_hook = self._count
        self.grid.pair_steer = self.pair_steer
        self.grid.step()
        for tick, (x, y), port, value in self.grid.outputs[self.seen_outputs:]:
            index = x if port in "NS" else y
            window = self.outputs.setdefault(f"{port}{index}", [])
            window.append([tick, value])
            del window[:-OUT_KEPT]
        self.seen_outputs = len(self.grid.outputs)
        for e in self.grid.events[self.seen_events:]:
            self._remember(e)
        self.seen_events = len(self.grid.events)
        del self.history[:-HISTORY_KEPT]

    def _remember(self, e):
        """Note what a linked rule did, and any links that faded."""
        x, y = e.cell
        if e.link:
            pair = e.note == "joins"
            self.history.append({
                "x": x, "y": y,
                "entry": e.first_port + e.port if pair else e.port,
                "values": [e.first, e.value] if pair else [e.value],
                "answer": e.result, "sent": list(e.sent),
                "way": turning(e.rule, e.result, e.link[1]),
                "strength": e.link[1][0], "lean": e.link[1][1]})
        for (port, _), strength in e.faded:
            self.history.append({"x": x, "y": y, "entry": port,
                                 "faded": strength})

    def run(self, max_ticks=1000):
        for _ in range(max_ticks):
            if not self.busy():
                return True
            self.step()
        return not self.busy()

    # ---- views ------------------------------------------------------------------
    def board_check(self):
        """Why this setup would not go on the pair-cell board, if it would not."""
        problems = []
        if self.grid.mode == "state":
            problems.append("the board has no 'state' mode")
        if self.grid.width > 4 or self.grid.height > 4:
            problems.append("the board build is 4 x 4")
        if self.grid.expire or self.grid.cell_expire:
            problems.append("the board does not expire waiting values yet")
        if self.grid.cell_watchdog:
            problems.append("the board has one watchdog for all cells, not one per cell")
        if self.grid.watchdog > 3:
            problems.append("the board's watchdog is 0 (off) to 3 scanner laps (and needs the build with WATCH=1)")
        for cell, table in sorted(self.grid.rules.items()):
            try:
                pair_config(table)
            except ValueError as err:
                problems.append(f"cell {cell[0]},{cell[1]}: {err}")
        return problems

    def state(self):
        g = self.grid
        return {
            "width": g.width, "height": g.height, "mode": g.mode,
            "tick": g.tick, "busy": self.busy(),
            "rules": self.rule_list(),
            "held": [[x, y, v] for (x, y), v in g.held.items()],
            "waiting": [[x, y, side, [v for _, v in q]]
                        for (x, y), queues in g.waiting.items()
                        for side, q in queues.items()],
            "depth": g.depth, "lost": g.lost,
            "expire": g.expire, "cell_expire": [[x, y, n] for (x, y), n in sorted(g.cell_expire.items())],
            "expired": g.expired,
            "watchdog": g.watchdog, "cell_watchdog": [[x, y, n] for (x, y), n in sorted(g.cell_watchdog.items())],
            "errors": [[t, code, c[0], c[1], d] for t, code, c, d in g.errors], "orphans": self.orphans(),
            "when_full": g.when_full, "stalled": g.deadlocked, "waited": g.waited,
            "feeds": self.feeds(),
            "flight": [{"x": c[0], "y": c[1], "port": p, "history": h, "value": v}
                       for c, p, h, v in g.pending],
            "fired": [{"x": e.cell[0], "y": e.cell[1], "port": e.port,
                       "value": e.value, "result": e.result,
                       "matched": e.note == "waits" or e.rule is not None}
                      for e in g.events if e.tick == g.tick - 1],
            "queues": self.queues,
            "outputs": self.outputs,
            "log": [_describe(e) for e in g.events[-LOG_KEPT:]],
            "board": self.board_check(),
            "history": self.history,
            "names": self.names,
            "web": self.web_list(),
            "web_fade": self.web_fade,
            "web_commit": self.web_commit,
            "pair_steer": self.pair_steer,
            "unsaved": self.unsaved(),
            "contexts": self.match(), "calibration": self.calibration,
            "active": self.active,
            "live_map": len(self.live_map),
            "seed_cap": self.seed_cap,
        }

    def rule_list(self):
        rules = []
        for (x, y), table in sorted(self.grid.rules.items()):
            for (port, history), r in sorted(table.items()):
                learned = self.grid.links.get(((x, y), (port, history)), (0, 0, 0))
                strength, lean, missed = learned
                rules.append({
                    "x": x, "y": y, "port": port, "history": history,
                    "op": r.op, "k": r.k,
                    "out": r.out if r.out == "opposite" else list(r.out),
                    "store": r.store, "mark": r.mark, "swap": r.swap,
                    "turn": r.turn, "link": r.link, "fade": r.fade,
                    "strength": strength, "lean": lean, "missed": missed,
                    # which way a linked rule turns its outputs now: -1, 0 or 1
                    "way": turning(r, 0, learned) if r.link else 0})
        return rules

    # ---- files ------------------------------------------------------------------
    def save(self):
        self.commit()   # saving to a file is a save point
        g = self.grid
        return {"width": g.width, "height": g.height, "mode": g.mode,
                "depth": g.depth, "expire": g.expire, "when_full": g.when_full,
                "cell_expire": [[x, y, n] for (x, y), n in sorted(g.cell_expire.items())],
                "watchdog": g.watchdog, "cell_watchdog": [[x, y, n] for (x, y), n in sorted(g.cell_watchdog.items())],
                "rules": self.rule_list(),
                "context": {"names": [[n, v] for v, n in sorted(self.names.items())],
                            "web": [[a, b, s, l] for (a, b), (s, l) in sorted(self.web.items())],
                            "fade": self.web_fade, "seed": self.seed_cap, "commit": self.web_commit, "pair_steer": self.pair_steer,
                            "library": self.contexts, "active": self.active, "calibration": self.calibration,
                            **({"aliases": self.aliases} if self.aliases else {}),
                            **({"other": self.other} if self.other else {})}}

    def load(self, data):
        fresh = Session(data["width"], data["height"], data["mode"],
                        data.get("depth", 16), data.get("expire", 0), data.get("when_full", "wait"))
        for r in data["rules"]:
            if r.get("wait"):
                raise ValueError("saved before pair rules: set the two-input "
                                 "cells again")
            fresh.grid.set_rule(   # strict: a clash is an error
                (r["x"], r["y"]), r["port"], r["history"], r["op"], r["k"],
                r["out"], r["store"], r["mark"], r.get("swap", False),
                r.get("turn", False), r.get("link", 0), r.get("fade", 0))
            strength, lean, missed = (_number(r.get(name, 0))
                                      for name in ("strength", "lean", "missed"))
            if not (0 <= strength <= STRENGTH_MAX and LEAN_MIN <= lean <= LEAN_MAX
                    and 0 <= missed <= FADE_MAX):
                raise ValueError("a learned link in the file is out of range")
            if strength and r.get("link"):
                key = ((r["x"], r["y"]), (r["port"], r["history"]))
                fresh.grid.links[key] = (strength, lean, missed)
        for x, y, n in data.get("cell_expire", []):
            fresh.set_cell_expire(x, y, n)
        fresh.set_watchdog(data.get("watchdog", 0))
        for x, y, n in data.get("cell_watchdog", []):
            fresh.set_watchdog(n, x, y)
        context = data.get("context", {})
        fresh.set_context("\n".join(f"{n} = {v}" for n, v in context.get("names", [])))
        fresh.set_web_rules(context.get("fade", 0), context.get("seed", STRENGTH_MAX), context.get("commit", 3),
                             context.get("pair_steer", False))
        for lname, snap in context.get("library", {}).items():
            check = Session()
            check.set_context("\n".join(f"{n} = {v}" for n, v in snap["names"]))
            for a, b, s, l in snap["web"]:
                if not (0 <= s <= STRENGTH_MAX and LEAN_MIN <= l <= LEAN_MAX):
                    raise ValueError(f"a link in the stored context '{lname}' is out of range")
            fresh.contexts[lname] = {"names": [list(x) for x in snap["names"]],
                                     "web": [list(x) for x in snap["web"]],
                                     **({"aliases": dict(snap["aliases"])} if snap.get("aliases") else {}),
                                     **({"other": snap["other"]} if snap.get("other") else {})}
        fresh.aliases, fresh.other = dict(context.get("aliases", {})), context.get("other")
        cal = context.get("calibration")
        if cal is not None:
            if not (isinstance(cal.get("offsets"), dict) and all(isinstance(v, (int, float)) for v in cal["offsets"].values())
                    and (cal.get("margin") is None or isinstance(cal.get("margin"), (int, float)))):
                raise ValueError("the calibration in the file is not in the form this program writes")
            fresh.calibration = cal
        active = context.get("active")
        fresh.active = active if active in fresh.contexts else None
        for a, b, s, l in context.get("web", []):
            if not (0 <= s <= STRENGTH_MAX and LEAN_MIN <= l <= LEAN_MAX):
                raise ValueError("a link in the saved context is out of range")
            fresh.web[(a, b)] = [s, l]
        self.__dict__.update(fresh.__dict__)   # only if every rule was good


def _wire(side, single):
    """The side a one-input side just passes on to, or None if it does more."""
    if len(single) != 1:
        return None
    history, r = single[0]
    if history != ANY or r.op != "pass" or r.turn or r.link or r.store is not None:
        return None
    out = (OPPOSITE[side],) if r.out == "opposite" else r.out
    return out[0] if len(out) == 1 else None


def _number(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f"'{value}' is not a number") from None


def _byte(value):
    value = _number(value)
    if not 0 <= value <= 255:
        raise ValueError(f"{value} is not a byte (0 to 255)")
    return value


def _signed_byte(value):
    """An input may be typed as -128..255; negatives are stored as a byte."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"'{value}' is not a number") from None
    if not -128 <= number <= 255:
        raise ValueError(f"{number} does not fit a byte (-128 to 255)")
    return number & 0xFF


def _describe(e):
    gone = "".join(f", {value} waiting from {side} expired" for side, value in e.expired)
    return _what(e) + gone


def _what(e):
    history = "" if e.history in (ANY, START) else f" history {e.history}"
    text = f"tick {e.tick}: cell {e.cell[0]},{e.cell[1]} got {e.value} on {e.port}{history}"
    if e.note == "waits":
        return text + ", queued, waits for a partner"
    if e.note == "full":
        return text + ", QUEUE FULL, dropped"
    if e.note == "unmatched":
        return text + (f", no rule for {e.first_port} then {e.port}, "
                       f"both dropped ({e.first} and {e.value})")
    if e.rule is None:
        return text + ", no rule, dropped"
    k = e.held_before if e.rule.k == "held" else e.rule.k
    if e.note == "joins":
        a, b = e.first, e.value
        if e.rule.swap:
            a, b = b, a
        k, left = b, a
        text += (f", {e.first_port} then {e.port} ({e.first} then {e.value}): "
                 f"{a} {e.rule.op} {b}")
    else:
        left = e.value
        text += f", {e.rule.op}" + ("" if e.rule.op == "pass" else f" {k}")
    if e.rule.op == "sub" and e.result is not None and left < k:
        text += f" (negative: {e.result - 256})"
    if e.result is None:
        text += ", blocked"
    elif e.sent:
        text += f" -> {e.result} to {' '.join(e.sent)}"
        if e.link:
            step = turning(e.rule, e.result, e.link[1])
            way = {1: "turned clockwise", 0: "straight", -1: "turned anticlockwise"}[step]
            text += f" ({_link_change(e.link)}, {way})"
        elif e.rule.turn:
            way = ("straight, zero" if e.result == 0 else
                   "turned clockwise, positive" if e.result < 128 else
                   "turned anticlockwise, negative")
            text += f" ({way})"
    else:
        text += f" = {e.result}, not sent"
    if e.link and (e.result is None or not e.sent):
        text += f" ({_link_change(e.link)})"
    for (port, _), strength in e.faded:
        name = f"{port[0]} then {port[1]}" if len(port) == 2 else f"{port} alone"
        text += f", {name} link fades to " + (str(strength) if strength else "nothing")
    if e.held_after != e.held_before:
        text += f", held {e.held_before} -> {e.held_after}"
    return text


def _link_change(change):
    (strength, lean), (new_strength, new_lean) = change
    return (f"link strength {strength} -> {new_strength}, "
            f"lean {lean:+} -> {new_lean:+}")


__all__ = ["Session", "PORTS", "MODES"]
