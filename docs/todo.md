# Open items

Next
- [x] Run the 4 x 4 board design on the Tang (2026-12-08, all pass).
- [ ] `--size` option; build upwards to find the real limit (estimate: 8 x 8
      comfortable, 9 x 9 stretch).
- [x] Traffic test built and run in simulation (2026-12-08).
- [x] Run the traffic test on the board (2026-12-08, all delivered).
- [x] Visual front end (`vm/`, 2026-12-08).
- [x] Wait-for-partner rule in simulator and front end (2026-12-08).
- [x] Where and when: 4 single and 12 ordered-pair rules per cell (simulator).
- [x] Opposite outputs and turn-by-sign, singles and pairs (simulator).
- [x] Pair rules and turn-by-sign in the hardware cell; cost measured (2026-12-08).
- [x] Run the pair board on Alan's Tang (2026-12-08, all pass).
- [x] Weighted links, first rules, in simulator and front end (2026-12-08).
- [x] Links: strength from meeting, fading, no lock, per cell (simulator).
- [ ] Links: tune the strength needed and fade rate by trying them.
- [x] A larger model: two levels of links (2026-12-09, PC; card job added).
- [x] Waiting values expire after E arrivals (simulator and front end, 2026-12-09).
- [ ] Expiry in the hardware cell; measure cost.
- [ ] Try expiry values on the two-level example; grid-wide or per cell?
- [x] Run the two-level job on Alan's Tang (2026-12-09, all pass).
- [x] Weighted links in the hardware cell; Tang cost measured (2026-12-08).
- [x] Run the link jobs on Alan's Tang (2026-12-09, all pass).
- [ ] Measure speed with fading links (expect about 20 clocks more per firing).
- [ ] Kintex build: same cell, new wrapper; reuse S-Core's JTAG link (`docs/kintex.md`).
- [ ] Size: mixed cell types, or one set of logic shared between several cells?
- [ ] Where, next level: should pair rules also look at each value's route
  (history)? Origin or treatment tags later if a job needs them.
- [x] Queue for waiting arrivals, adjustable depth, in simulator and front end.
- [ ] Full queue: board makes the sender wait, simulator drops. Make them agree.
- [x] Send a front-end setup to the board (host.pairs --setup).
- [ ] Cell rules for training / setup: how two inputs and the held byte change
      the outcome, and tuning by changing rules.
- [ ] Fair turn-taking between ports, instead of fixed N-first priority?

Later
- [ ] One run on the board's serial port answered `.0Ki` instead of the
      identify reply; the next run passed. Cause not known; watch for it.
- [ ] Feed from the edges only, instead of injecting into any cell.
- [ ] Hold data on the board: block RAM first, then the Tang's SDRAM (S-Core
      already has a controller), with buffers at the edges. UART then only
      loads rules and data and reads results.
- [ ] Serial links between cells.
- [ ] 8-way links (history then needs 4 bits).
- [ ] Deadlock when cells send into each other in a ring.
- [ ] Simulate a whole grid with random rules against the Python simulator.
- [ ] Second link: ESP32 to the Tang over SPI, as a real input source. Wiring
      and notes are on the Imago-Unicell `Hex-N` branch,
      `docs/hex-n/LINK_TEST_v1.md` (CS 73, SCLK 74, MOSI 75, MISO 76,
      READY 77).
- [x] Context table at the edges, web of meanings saved with it (PC, 2026-12-09).
- [x] Web seeds new cell links (2026-12-09).
- [x] Web fading and a seed cap, both off by default (2026-12-09).
- [ ] Stored contexts with an overlap matcher; web pruning by strength; self-set steers-at (see docs/hexn-ideas.md). Hardware table later.
- [x] Test and example where a carried-over web changes routing (2026-12-09).
- [ ] Next: stored contexts + overlap matcher choosing between two contexts for the same names.
- [x] Web saved at set points: button, automatic at a chosen strength, on table change and file save (2026-12-09).
- [ ] A cell link is per route, not per name: the tally per pair is the Session's. If this goes to the card, decide where the pair tally lives.
- [x] Stored contexts with an overlap matcher and switching (2026-12-09).
- [ ] Matcher: score lean agreement for contexts sharing the same pairs; optional automatic matching every N joins.
- [ ] LATER (Alan, 2026-12-09): let a stored context also carry its rule set, so switching context changes what the cells do (transformation), not only which way they send things.
- [ ] Decide where the table, web and stored contexts live once this goes on a card (host or card); see the answer in docs/findings.md if written.
- [~] First version done 2026-12-09 (vm/cli.py, vm/commands.py, docs/cli.md; web and CLI share act()); still open: the card's board commands on the CLI, a front end that issues the same commands to the card. Original ask: a command-line interface to the simulator that is a second way in to the same thing as the web front end, not a separate tool. Both drive the one Session (vm/session.py), so a user can work from either, and the web page can be driven by or mirror what the CLI does. Every option the web front end has gets a CLI form: send values (names or numbers), step/run/reset/forget, edit rules, set the table and the web settings (fade, seed cap, save strength), Save to web, store/switch/delete contexts, match and switch to best, load/save setups, load examples, show outputs/history/web/library. Design it so new options are added once and appear in both.
- [ ] Seen in use (Alan's screenshot, 2026-12-09): door-then-key (result +5) and key-then-door (result -5) both turn clockwise in the same cell, because the cell link is per route (N then W) and its lean stayed positive (+7, then +6, +5). The web keeps the pairs apart (door,key +7; key,door -2) but only seeds a link; the cell does not look up the pair as it arrives. Option: let a linked cell consult the web per pair, so the pair's own lean steers. Needs a design decision on cost and on the card.

- [x] Per-pair steering as a setting, off by default (2026-12-09). Open: make it the default? how a card would hold a pair id.
- [x] Item 1, pair links in a small per-cell table: simulated, 16 or 32 slots with an 8-bit tag and "age" looks enough (2026-12-09, docs/findings.md). Next: front-end switch, synthesis and timing of the slot RAM (size study), seeding slots from the host.
- Alan's order for the pre-build items (2026-12-09), one at a time in the simulator: 1 pair slots (done); 2 full queue (stop the drop so a full queue suspends the sender, tie it to the clock); 3 expiry in hardware, grid-wide or per cell; 4 tuning and fade rate tied to the clock or to the passage of data; 5 fair turn-taking between ports, with the warning that it changes arrival order and so the predictability of the system.
- [x] Item 2, full queue: the simulator now makes the sender wait by default, like the board (2026-12-09, docs/findings.md). Open: a board-level overload job (host must send several values before waiting); board queue is 8 per group, simulator default 16 (board check should flag more than 8); the cascade is not yet checked in a board-level RTL run.
- [ ] PARKED for the Kintex side (Alan, 2026-12-09): keep the table of meanings (and the web and stored contexts) in block RAM on the card, so updating and loading it is quick; after a reset the card reads its details from the block RAM itself. The host then only streams data through, and all the updating happens on the card. Probably suits the Kintex card better; the Tang does have block RAM, but check how much is spare next to the cell link RAM before relying on it. Goes with the open questions of where the pair tally lives and how a card cell gets seeded from the web.
- [x] Item 3, expiry: per-cell number beats one grid-wide number (411 vs 219 of 600) and unclogs cells that would otherwise stall (2026-12-09, docs/findings.md). Open: front-end field for a cell's own expiry (the server path /cellexpire exists); synthesis of the stamp and head check; board support.
- [ ] Stalled arrays (Alan, 2026-12-09, to address when he is back): a stuck cell or part of a larger array may cause trouble in a bigger run. Ideas to try in the simulator on larger grids: how far a stall spreads, a give-up time for a held packet (dropped and counted), expiry as the cure for orphans (it removed every stall in the expiry study), and what the host sees (STALLED).

- [x] Item 4, tuning and fade rate: tie both to the passage of data (firings at the cell), not the clock; lazy-stamp fade matches the sweep exactly and removes the ~20-clock busy period (2026-12-09, docs/findings.md). Open: build the lazy stamp in RTL (5-bit counter, stamp per link/slot, wrap guard); lean range as a setting (2 or 3 bits); front-end field for it.
- [x] Item 5, fair turn between ports: simulated as Grid(port_turn="rotate"); it changes 42 to 90% of outputs on order-sensitive grids and makes one cell's answer vary, so keep fixed N,E,S,W as the default and as part of the definition (2026-12-09, docs/findings.md). Open: check the RTL arbiter's tie-break and whether it takes one arrival per clock; front-end switch for port_turn (off).
- [x] Stalled arrays step 1, causes (2026-12-09, docs/findings.md): starved partner side with a full queue is the root; clashing simultaneous inputs spread it into blocked chains and rings; deeper queues help most; arrival-counted expiry cannot cure a stall.
- [ ] Stalled arrays step 2: try a give-up that counts offers or ticks of waiting (drop and count the oldest held value, or the one that blocks), measure stalls cured and values lost; also a "starved" signal to the host naming the cell and side.
- [x] Stalled arrays step 2, detection: watchdog on a held value (W of 2 to 5 ticks) caught every stuck grid with almost no false alarms; the in/out count only reports orphans (2026-12-09, docs/findings.md). Open: look at the UniCell sentinel design and reuse it; per-cell W setting; host report naming cell and side; the give-up action (drop and count) triggered by the watchdog; RTL counter.
- [x] Stalled arrays step 3, watchdog and error flags in the simulator, Session and front end; E_HELD=1, E_ORPHAN=2; false flags go to the host to correct (2026-12-09, Alan's decision). Open: RTL counter and error codes over the board link (match the host's existing scheme); give-up action; per-cell field in front end (server path takes x,y already).
- [x] Watchdog as a scanner, in the simulator and Session (2026-12-09, Alan's design): cells show blocked and set a took-data bit, the scanner keeps the strikes; W in laps; caught every stuck grid with no false alarms at W=1 to 3 (docs/findings.md). Open: RTL for the scanner and the took-data bit (no bitstream until batched with other card changes); error codes over the board link; give-up action.
- [x] Scanner watchdog in RTL and costed (2026-12-09): +292 LUT4 (2.6%), +93 DFF, no RAM, no Fmax loss on the 4x4 pair board; tested in iverilog on the board with a real stall (docs/findings.md). Open: host side (D, F, X calls and mapping to E_HELD), choose limit and shift on a card, batch the next bitstream with other card changes (Alan wants builds kept to a minimum).
- [x] LLM side-helper road map, step 1 (2026-12-09): ingest of names and web from text (vm/ingest.py) and the controlled context-matching test (examples/context_task.py): ordered web wins where direction matters, small web loses almost nothing against full counts.
- [ ] LLM side-helper next: a job file format (own names table, token streams, question, frozen or learning web, small reply: context, strength and lean, steering pairs, error flags); an ingest command in the front end and CLI; real-corpus test against a bigram or embedding baseline (needs a corpus from Alan); token clustering into at most 255 concepts; orphans reported as "no known relation"; faster board link (SPI from the ESP32, PCIe on the Arria or Kintex cards) and streams instead of one packet per command; the matcher scoring lean agreement.
- Scaling note (Alan, 2026-12-09): this is a small model of the principle; much larger arrays and tables could prove their worth well beyond what can be run on the Kintex or Arria cards. Keep the studies parameterised by array size, table size and queue depth so results extrapolate, and say where a result depends on the 4x4 size.
- [x] Real-text test on Alan's attached book (2026-12-09, docs/findings.md): bag of words beats the ordered web for topic matching; weighted 3-bit web close to full-count bigrams; the 64-word table loses little.
- [ ] Matcher and weighted score need normalising by web size (the weighted score favours the biggest web); try probability-style scoring from strength and lean. Then test where order should matter on real text: code against prose, or ordered relations such as "x before y" statements.
- [x] Gutenberg test tool and first run (2026-12-09): examples/author_test.py; fiction against technical text with subject words dropped: order adds 1 to 2 points over word counts. Waiting on more authors from Alan for the real author test (train on one book, test on another, 3 or 4 authors).
- [x] Four-author style test (2026-12-09, docs/findings.md): order adds 3 to 4 points over word counts at 40 to 80 words, nothing below 20; weighted 3-bit web is within 1 point of full-count bigrams; the matcher's shared-over-union score is the weak part and needs replacing (normalised weighted score).
- [x] Author test across different books (2026-12-09, docs/findings.md): order adds 5 to 7 points at 80 words and 3 to 6 at 40 words, nothing at 20 or below; holds in both directions. Next: replace the matcher's shared-over-union score with a normalised weighted score and re-run all the tests with it.
- [x] Four-author cross-book test (2026-12-09): full-count bigrams +7 to +10 points over word counts at 80 words in both directions; the weighted 3-bit web lags when the contexts differ in training size (64 against 73), so normalising its score is the next fix and is now the priority.
- [x] Normalised web score vm/scoring.py (2026-12-09): removes the bigger-web bias; 3-bit web within 1 to 5 points of full-count bigrams. Open: use it in Session.match with a margin for "clear best" (changes the Switch to best match behaviour, to agree with Alan); keep real counts alongside the 3 bits when a card has the room.
- [x] Matcher uses the normalised score with a 7-to-1 margin for "clear best" (2026-12-09). Open: tune MATCH_MARGIN on real use; keep real counts beside the 3-bit strength.
- [x] Set file formats: context, job, reply (vm/jobs.py, docs/formats.md), text -> context command, server routes, page buttons (2026-12-09).
- [x] Calibrate "clear best" (2026-12-09): per-context offsets and a lead set from labelled held-out streams (jobs.calibrate; CLI holdout, calibrate, uncalibrate). Called streams were 87% right against a 90% target. Open: a confidence per call (not just a threshold), recalibrating when a web learns, calibrating on the card.
- [ ] Job format next: a CLI that runs a job file and writes the reply (same Session), a job-level "unknown token" policy (cluster to a concept instead of dropping), several questions per job, lean agreement in the score.
- [x] (2026-12-09, untried on a real card) CLI: put the board commands (host/aether_host.py: configure, send, read links, watchdog D/F/X) behind the same command names so the page and the CLI only issue commands when a card is attached.
- [x] On the real card: connect, run, check (SAME) and the stall with the WATCH=1 build flagging cell 0,0 all work (2026-12-09). Still to try: job and calibrate on the card, and a larger stall (several cells).
- [ ] Next: calibrate and clear best as commands that work on the simulator or the card (the matcher and jobs stay on the host; on the card the pairs of a stream are known from what was sent).
- [ ] Try `target card` + `job` and `calibrate` on the real card (only the stand-in so far); time a 180-stream calibration.
- [ ] Learning jobs on the card need the pairs and answers per join: not possible with today's board (no pair report).
- [x] jobs and calibrate on the real card agree with the simulator (2026-12-09), at about 27 ms a pair.
- [x] Faster batches on the card: bursts, one Q per burst, rules once per job (2026-12-09, 16 times faster). Open: pipeline across streams (several streams before reading), a faster link (SPI/PCIe).
- [ ] The "bad reply to reset" at a reload between streams: cause not confirmed (the 30 ms pause cured it); find out whether the board needs a gap after a run before a reload, and put it in the board's documented timing.
- [x] LLM side, first slice (2026-12-09): concept table for a whole vocabulary, aliases and catch-all in the context file, number tokens, `related` in a job and in the CLI (docs/llm-side.md).
- [ ] LLM side next: build the aliases from the LLM's own token embeddings (cluster to at most 255) instead of neighbour counts; a tokenizer-aware ingest (subword pieces, ids); clusters named by their members for the LLM to read; more questions per job (which concept is next, two tokens compared); a streaming reply; a way to rebuild the table as the corpus grows without losing the web.
