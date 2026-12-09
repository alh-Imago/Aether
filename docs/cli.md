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

## Calibrating "clear best"

The matcher's "clear best" only means something once it has been calibrated on streams whose true context is
known. Keep those streams apart from the text the contexts were built from.

    python3 -m vm.cli ingest all.txt --name table --out table.json          one shared table (concatenate the texts)
    python3 -m vm.cli example "learning link" + ingest a.txt --name A --table table.json --store + ingest b.txt --name B --table table.json --store
    python3 -m vm.cli holdout a2.txt --truth A --context A --out a_cal.json --streams 60 --length 200 + holdout b2.txt --truth B --context A --out b_cal.json --streams 60 --length 200
    python3 -m vm.cli calibrate a_cal.json b_cal.json --target 0.9 + match

`holdout` cuts labelled streams from a text (`--from 0.5 --to 1` takes the second half). `calibrate` runs them frozen,
stores each context's offset and the lead needed in the session (saved with it), and says how many streams would be
called and how many of those were right. If no lead reaches the target it says so, and no clear best is called.
`uncalibrate` goes back to the fixed lead of 2.0. `match` states which one is in force. Use one shared table
(`ingest --table`) for all contexts when calibrating, or the words a table keeps will give the author away.

## The card

The same commands go to the card when it is the target. The Session keeps the rules, names, web and
contexts; the card follows it (`vm/card.py`).

    python3 -m vm.cli card connect [PORT] + example "learning link" + send N1=9,9,9 W1=4,4,4 + run + show outputs links
    python3 -m vm.cli card connect + target sim      back to the simulator, card stays connected
    python3 -m vm.cli card connect + card check      run what is queued in the simulator, then the card, compare

- `card connect [PORT]` finds the Tang by its USB name if no port is given, checks it is the pair board, and
  makes the card the target. `target sim` / `target card` switch; `card disconnect` lets go.
- Rules are sent to the card at the next run after they changed (the page and CLI both just edit the Session).
- `send`, `step` (one value), `run`, `reset`, `watchdog`, `clearerrors` go to the board; outputs come back into
  `show outputs`, learned links into `show links`, watchdog flags into `show errors` (E1, cell only).
- The board takes values one at a time, each after the grid is quiet (as `host/pairs.py` does), so a run on
  the card is not tick-for-tick the simulator's; `card check` shows whether outputs and links still agree.
- `watchdog N` on the card is 0 (off) to 3 scanner laps, one setting for all cells, and needs the board built
  with `WATCH=1 fpga/build_tang.sh pair`. `card connect --shift N` sets how often the scanner visits.
- Names, the web, matching and jobs stay on the computer: the board works on numbers and has no command to
  write link state. `serve` with the card as target makes the page drive the card too.
- `job` and `calibrate` go to the card too when it is the target. The rules go in once per job; each stream starts
  with a reset (held values and traffic cleared, rules and the board's links kept; a job's scores do not depend on
  the links) and then goes in as bursts of up to 64 pairs with one Q per burst, because the grid takes a packet in
  microseconds and the serial link takes 350 for it, so nothing needs to wait for an answer between packets.
  A board that goes quiet mid-burst is reported as stalled, the rules are sent again, and the job carries on. The scores match the simulator's, but a pair's strength and lean in the reply are the web's own,
  because the board does not say which pairs met. A learning job (`"learn": true`) is refused on the card.
- Checked against a stand-in that speaks the board's serial protocol (`tests/fake_board.py`), not against a real
  card yet. The board's own logic is covered by the RTL tests.

A small self-contained check of jobs and calibration (a made-up language, no text needed), on the simulator or
the card, with the card's answers compared to the simulator's and the times printed:

    python3 -m examples.card_job_test
    python3 -m examples.card_job_test --card [PORT] [--streams 15] [--length 30] [--slow]

## Concepts and related

`ingest TEXT --name N --concepts [--own 100 --clusters 98 --vocab 4000] --out table.json` maps a whole vocabulary onto at
most 255 concepts (docs/llm-side.md); `--table table.json` makes other contexts share that table and mapping.
`related TOKEN... [--context NAME] [--top 8]` shows what the web has just after and before each token.
