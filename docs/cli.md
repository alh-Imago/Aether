# Command line

`python3 -m vm.cli ...` drives the same `Session` as the web page. Every command lives in `vm/commands.py`
(`act`), which the page's server and the command line both call, so a command added there is in both.

    python3 -m vm.cli example "running total" + send W2=4,5 + run + show outputs
    python3 -m vm.cli ingest book.txt --name fiction --out fiction.json
    python3 -m vm.cli job batch.json --out reply.json
    python3 -m vm.cli shell          # an interactive prompt
    python3 -m vm.cli serve          # the web page on the very same Session

- Commands joined by ` + ` run in order on one Session, so traffic sent by one is there for the next.
- Between runs, setup, table, web and stored contexts are kept in `--session FILE` (default
  `aether_session.json`); traffic in flight is not. `--no-save` leaves the file alone.
- `commands` lists them: example, examples, open, save, new, rule, delete, copy, clear, send, step, run,
  reset, forget, table, webrules, store, switch, drop, best, match, clearmap, commit, watchdog, cellexpire,
  clearerrors, exportcontext, importcontext, ingest, job, show, call, shell, serve.
- `show` takes status, outputs, names, web, library, errors, orphans, feeds, log, or any key of the state.
- `call /path '{json}'` reaches any command in `vm/commands.py` that has no friendly form yet.
- Errors print `error: ...` and give exit status 1, so scripts can tell.
- Not yet: the card. The board commands (`host/aether_host.py`) are not on this command line.
