# Findings

## 2026-12-08, simulator option A

- **Route:** with path history, a cell can treat the same value differently
  according to how it reached the previous cell. Without it, or with only the
  cell's own last arrival port, that cell cannot. This is true by design, so it
  checks the simulator rather than showing an advantage.
- **Order:** path history on its own cannot tell A-then-B from B-then-A when A
  and B are separate packets, because nothing in the cell changes. Plain cell
  state can. The order job in the first experiment therefore needs the cell to
  hold something (option B or C).
- A history field with four ports plus "none" fits in 3 bits. Eight ports plus
  "none" needs 4.
- Not modelled: serial timing, backpressure.

## 2026-12-08, held byte (option B)

Order job: A and B send the same value; one cell must answer differently for
A-then-B and B-then-A. See `sim/jobs.py`, run `python3 -m examples.order_job`.

- A and B on a shared link: succeeds with path history plus a held byte. Fails
  with no history, and with the cell remembering its own last arrival port.
- Without history it also succeeds if B's traffic takes a separate route to a
  different port. In this layout that costs 2 more cells and a longer path.
- So the gain shown so far is that path history lets two flows share a link
  and stay distinct. It is not something impossible without it.
- Cost not yet counted: the history bits on every link and in every rule
  lookup. Needs LUT figures from an FPGA build to compare fairly.
- Only one step: if one more shared cell sits between B and C, the difference
  is lost before it reaches C.

## 2026-12-08, longer reach (keep or overwrite)

A rule now chooses what history goes on the packet it sends: its own arrival
port (`mark="own"`) or the one that arrived (`mark="keep"`). No extra bits in
the packet; one extra bit in each rule. Run
`python3 -m examples.longer_reach`.

- With relays keeping, the order job works at every distance tried (0 to 20
  relay cells). With relays overwriting it fails from 1 relay.
- Cells used: n + 3 with history, 2n + 5 with a separate row for B, for n
  relays. This is for this hand-built layout and counts cells, not LUTs or
  wires.
- Still only one mark: of two joins in a row, a packet can carry the route into
  one of them, not both.
- With "keep" the field is no longer strictly "one step back". It behaves as a
  small tag, written where a rule chooses and read further on.

## 2026-12-08, LUT cost on the Tang Nano 20K

`fpga/cost_tang.sh`; Yosys 0.71 (`synth_gowin -nowidelut`) and
nextpnr-himbaechel-gowin, 27 MHz target, seed 1. 8-bit parallel links.
Figures from a cloud machine; nothing loaded on a board.

One cell, synthesis only:

| Version | LUT | ALU | FF | RAM16 |
|---|---|---|---|---|
| no history | 128 | 16 | 20 | 5 |
| history, full table | 143 | 16 | 23 | 10 |
| history, match | 143 | 16 | 23 | 6 |

3 x 3 grid, placed and routed, harness included:

| Version | LUT4 | per cell, about | vs no history | RAM16 | DFF | Fmax |
|---|---|---|---|---|---|---|
| no history | 1386 | 154 | - | 45 | 382 | 175 MHz |
| history, full table | 1792 | 199 | +29% | 90 | 412 | 134 MHz |
| history, match | 1562 | 174 | +13% | 54 | 412 | 181 MHz |

- "Match" keeps two rules per port and one history code to choose between them.
  The order and longer-reach jobs need no more than that.
- On these figures match pays for itself when sharing links saves more than
  about 12% of the cells; the full table, more than about 22%. Where nothing is
  shared, the history is pure overhead.
- Longer-reach job at 0 relays, estimated from the per-cell figures: 3 match
  cells (about 520 LUT4) against 5 plain cells (about 770).
- One seed, so treat small Fmax differences as noise.
- The Verilog cell matches the Python simulator on random rules and packets,
  one cell at a time. The grid has not been simulated as a whole.
- Limits of this cell: at most one packet per two clocks; cells sending into
  each other in a ring can deadlock; serial links not built or costed.

### Repeat on Alan's OptiPlex, 2026-12-08

Same script, his own tool versions.

| Version | One cell LUT / ALU / FF / RAM16 | 3x3 LUT4 | vs no history | Fmax |
|---|---|---|---|---|
| no history | 124 / 16 / 20 / 5 | 1488 | - | 169 MHz |
| history, full table | 133 / 16 / 23 / 10 | 1858 | +25% | 130 MHz |
| history, match | 137 / 16 / 23 / 6 | 1639 | +10% | 176 MHz |

Same ranking as the first run. Match: about +10 to +13%. Full table: about
+25 to +29%.

## 2026-12-08, board design (4 x 4, UART)

`fpga/build_tang.sh`: 16 match cells plus UART loader. LUT4 3341 of 20736, ALU
464, DFF 652, RAM16 96 of 648, Fmax 88 MHz against 27 needed (cloud machine).
In simulation, driven through the UART pins, five order-job layouts give the
same outputs as the Python simulator. Not yet run on a board.

## 2026-12-08, first run on hardware

Tang Nano 20K, built and loaded on Alan's OptiPlex: LUT4 3366 of 20736, ALU 600,
DFF 653, RAM16 96 of 648, Fmax 98 MHz against 27 needed. All five order-job
layouts gave the same outputs as the simulator. Serial link: the second SIPEED
interface (`/dev/ttyUSB2` on that machine).

## 2026-12-08, traffic test (simulation)

`host/traffic.py`. Two on-chip sources. "Shared road": A and B join, share 4
cells and are split by history at the end. "Separate rows": 4 cells each, no
history. 100 packets per source, one every `period` clocks.

| Period per source | Shared, 4 cells | Separate, 8 cells |
|---|---|---|
| 16 | 1593 clocks | 1591 clocks |
| 4 | 405 | 403 |
| 2 (flat out) | 405 | 205 |

- A cell takes at most one packet every 2 clocks. Up to a period of 4 per source
  the shared road keeps up; beyond that it takes twice as long.
- Flat out, the fixed N-first priority serves all of A before B is let through
  (A done at clock 199, B at 399).
- Nothing lost or misrouted in any run, including a gate-level check of the
  synthesised design (20 packets, period 2).
- Board build with the traffic sources: LUT4 4756 of 20736, Fmax 92 MHz.

## 2026-12-08, traffic test on hardware

Alan's Tang Nano 20K: LUT4 4855 of 20736, ALU 758, DFF 1093, RAM16 96 of 648,
Fmax 81 MHz against 27 needed. Order jobs ALL PASS. 1000 packets per source,
all delivered correctly in every run.

| Period per source | Shared, 4 cells | Separate, 8 cells |
|---|---|---|
| 32 | 31977 clocks | 31975 clocks |
| 8 | 8001 | 7999 |
| 5 | 5004 | 5002 |
| 4 | 4005 | 4003 |
| 3 | 4005 | 3004 |
| 2 (flat out) | 4005 | 2005 |

- Same shape as the simulation: the shared road tops out at a period of 4 per
  source, about 13.5 million packets a second in total at 27 MHz. Separate rows
  reach about 27 million with twice the cells.
- A is favoured when overloaded: at period 3 it finishes at clock 2999 and B at
  3999; flat out, 1999 and 3999.

## 2026-12-08, wait for partner (simulator only)

A held byte alone cannot join two inputs: nothing says whether it is occupied,
so an early second input runs against 0 or a stale value. A rule can now be
marked wait: first arrival is held and nothing is sent; an arrival from another
side runs its own rule as "first op second" and empties the cell. A side whose
rule is not marked wait acts at once (Alan's definition).

- Same op on both sides (add): either order gives the same answer.
- Sub on both sides: 10 then 5 gives 5; 5 then 10 gives -5 (byte 251).
- With mark="own" the result carries the SECOND arrival's port, so the next
  cell can route on who came first.
- Open: a second arrival from the same side replaces the waiting value (data is
  lost). Not in the hardware cell yet.

## 2026-12-08, queue for waiting arrivals (simulator only)

Alan's pipelining idea. Wait arrivals now go into a per-cell queue (default 16,
set per grid), separate from the held byte. A partner takes the oldest.

- Only one side is ever queued, so one queue per cell is enough.
- N: 10 20 30 then W: 1 2 3 with sub gives 9 18 27.
- "First" is decided pair by pair: once the queue drains, whichever side gets in
  next becomes the left-hand value, so the sign of a subtract can follow timing.
- Full queue: the newest arrival is dropped and counted. Making the sender wait
  needs backpressure, which the simulator does not model.

## 2026-12-08, two-input is a property of the cell

Alan: if a cell's job takes two inputs it must always wait, or it runs against 0.
A cell is now one-input or two-input, never a mix, and a two-input rule set on
"any side" makes every side wait. The older "held value" example is renamed: it
is not a two-input cell and can run against 0.

## 2026-12-08, where and when: 16 entries (simulator only)

Alan: four sides give four singles and the pairs, and each pair can be reversed
because the order of arrival is known. That is 4 + 12 = 16 entries per cell.

- A rule is keyed by a side ("N") or an ordered pair ("NW": N then W).
- A side is one-input or paired, not both. Different sides of one cell can differ.
- swap computes "second op first", so WHERE can fix the sum (always N - W) and
  WHEN can still pick a different operation or exit.
- A pair order with no rule uses up both values: an "A then B" detector.
- Each side now has its own queue; a partner takes the oldest waiting value.
- Pair rules do not look at history yet.

## 2026-12-08, outputs: opposite, then turned by sign (simulator only)

Alan's basic output set: a single goes to the opposite side, a pair to both
opposites. The result then steers it, for singles and pairs alike: positive
turns the outputs one step clockwise, zero leaves them, negative one step
anticlockwise.

- "Sign" is the result read as a signed byte, so 128 to 255 count as negative.
  A sum that overflows (100 + 100) therefore turns anticlockwise.
- N - W then steers three ways: a compare that routes, with no separate branch.
- A pair sends two copies of the result, so a grid of such cells can multiply
  traffic.
- Outputs only, not on the board yet.

## 2026-12-08, where-and-when cells in hardware (run on a board the same day, below)

`fpga/aether_pair_cell.v`, `fpga/build_tang.sh pair`, `host/pairs.py`.
16-entry table plus 4 history entries, two 8-deep queues, opposite outputs,
turn by sign. Checked: random cells against the simulator (iverilog), the board
through its UART pins, and a few jobs on the synthesised gates.

4 x 4 board, placed and routed here:

| | First design | Pair cells |
|---|---|---|
| LUT4 (of 20736) | 4781 | 8174 |
| ALU | 692 | 1012 |
| DFF | 1092 | 1604 |
| RAM16 (of 648) | 96 | 240 |
| Fmax (needs 27) | 102 MHz | 59 MHz |

One cell on its own, synthesis only:

| Cell | LUT | ALU | DFF | RAM16 |
|---|---|---|---|---|
| Full pair cell | 308 | 30 | 55 | 15 |
| without turn-by-sign | 294 | 30 | 55 | 14 |
| without swap | 297 | 30 | 55 | 15 |
| without history rules | 265 | 30 | 52 | 8 |
| without pairs and queues | 165 | 16 | 23 | 13 |
| First design's cell | 143 | 16 | 23 | 6 |

- Pairs and queues are most of the growth (about 143 LUT a cell); history about
  43 LUT and 7 RAM blocks; turn and swap about a dozen LUT each.
- Speed in simulation: 3 clocks per pair flat out, about 9 million pairs a second
  per cell at 27 MHz, none lost.
- Two queues are enough because sides that pair with each other can never both
  be waiting. The one shape that would need arrival times is refused.

## 2026-12-08, pair board on Alan's Tang Nano 20K

LUT4 8021 of 20736, ALU 1078, DFF 1605, RAM16 240 of 648, Fmax 65 MHz against 27
needed. ALL PASS: 12 where-and-when and example jobs and the 5 order jobs match
the simulator.

One cell, 1000 pairs, two copies of each answer, all 2000 delivered:

| Period per source | Clocks | Million pairs/s at 27 MHz |
|---|---|---|
| 16 | 15989 | 1.69 |
| 6 | 5999 | 4.50 |
| 4 | 4001 | 6.75 |
| 3 | 3002 | 8.99 |
| 2 (more than it can take) | 3002 | 8.99 |

Ceiling is 3 clocks a pair: one to queue the first value, two to calculate and
send. Offered more than that, the senders wait and nothing is lost.

## 2026-12-08, weighted links (simulator only)

Alan: two inputs that meet become linked by a weight, positive results raise it,
negative lower it, and the weight bears on where the outcome goes. Starting
rules, agreed as a first try: one score per table entry (so N-then-W and
W-then-N learn separately), only the sign of the result moves it, range -8 to +7,
turns at an adjustable threshold, no locking, no fading.

- With threshold 3, results + + + - - leave: straight, straight, turned,
  straight, straight. One odd value does not swing an established link until the
  score drops under the threshold.
- A score well past the threshold takes several opposite results to undo: at +4,
  a negative result still leaves clockwise.
- Reset keeps scores, "Forget links" clears them, saved setups include them.
- Open: should meeting alone strengthen a link; lock at full strength; fade when
  unused.

## 2026-12-08, links get strength and fading (simulator only)

For use as context processing, one score was not enough: a pair that met often
with results both ways looked unknown. Each link now holds two numbers. This
replaces the single score and threshold above.

- Strength (0 to 7): up one on every use of the entry, whatever the result,
  including zero or blocked.
- Lean (-8 to +7): up or down with the sign of the result.
- Below the strength needed, outputs go straight. From there up, the sign of the
  lean turns them (a lean of 0 goes straight).
- Fading: a link loses one strength each time its cell has run F other entries
  since it was last used. Elapsed ticks do not count. At 0 it is forgotten, lean
  included. F = 0 never fades. No locking; a fixed rule does "always C".
- "Other entries" includes the reverse order of the same two sides, as that is a
  separate entry. Pairs with no rule do not count.
- Everything is local to one cell. Saved scores from the first version are not
  carried over.
- Open: whether the strength needed and F feel right (3 and 3 in the example);
  hardware cost, not yet measured.

## 2026-12-08, weighted links in the hardware cell (Tang build)

Same rules as the simulator. Each of the 20 table entries has strength, lean and
passed-over count in distributed RAM. Fading walks the entries one per clock
after a rule fires, so a cell with a fading link accepts nothing for 20 clocks.
Cells with no fading link are not slowed. Links survive a board reset and are
forgotten when rules are loaded. The board identifies as 'L' so that older
bitstreams are refused.

4 x 4 pair board, open Gowin flow, built here (not yet run on a board):

| | before links | with links | available |
|---|---|---|---|
| LUT4 | 8174 | 11362 | 20736 |
| ALU | 1078 | 1810 | 15552 |
| DFF | 1605 | 2111 | 15552 |
| RAM16 | 240 | 400 | 648 |
| Fmax | 65 MHz (Alan's build) | 51 MHz | needs 27 |

- RTL simulation: random single cells with random links and fades match the
  simulator output for output and state for state. Five deliberate faults in the
  cell were each caught.
- The whole board, driven through its UART pins in simulation, matches the
  simulator on three link jobs, including reading the links back.
- Estimate, not built: 5 x 5 would be about 85% of LUT4 and 96% of RAM16, so
  4 x 4 is the sensible Tang size with every feature in every cell.

## 2026-12-09, links run on Alan's Tang: ALL PASS

His build: LUT4 11392 / 20736, ALU 2010, DFF 2112, RAM16 400 / 648, Fmax 56 MHz.
All 12 example jobs, 3 link jobs and 5 order jobs matched the simulator. Links
read back from the card: N>W 3/+3; N>W 3/-3; after the fade-and-return job
E>S 6/+6 and N>W 3/+5. Speed with no fading link is unchanged: 3 clocks per
pair, 8.99 million pairs/s, nothing lost. Speed with fading not yet measured.

## 2026-12-09, two levels of links (4 x 4 example "two levels")

No new cell behaviour. Cells 1,1 and 2,2 each learn one pair. Unestablished
answers leave the grid; established ones turn into cell 1,2, which learns
whether the two go together. Output at W2 therefore means both pairs are
established and have met three times at the top cell.

- Learning is layered by routing alone: the top cell sees only what the lower
  links have established.
- A value waiting at the top cell never ages. Link strength fades, queued values
  do not, so an old answer can pair with a much later one (tested: 99 left
  waiting joins the next 7). For context use this probably needs a rule.
- Which arrival order a cell learns depends on route length. In the front end
  cell 2,2 sees E before N (one hop against two); sent one at a time to the
  board it sees N before E. Each order is a separate link.
- Pressing Reset between sends empties the waiting queues (links are kept).

## 2026-12-09, two levels of links run on Alan's Tang: ALL PASS

Existing image, no rebuild. Links read back from the card: 1,1 N>W 5/+5,
2,2 N>E 5/+5, 1,2 N>E 3/+3, matching the simulator. As noted above, 2,2 learns
N then E here because the values are sent one at a time.

## 2026-12-09, waiting values can expire (PC only); edge boxes labelled

Alan agreed old waiting values should be dropped. Setting "expire" = E, for the
whole grid, 0 = never (the default, so earlier results are unchanged): a waiting
value goes once E further arrivals have come to its cell without taking it.

- Counted in arrivals, not rule firings: a cell with only one side arriving
  fires nothing, and would never clear.
- Not time: if nothing arrives at a cell, its values stay.
- With a long queue on one side, newer values push out older ones.
- Not in the hardware yet; the board check says so.

The front end now outlines edge inputs that feed a working cell and names it.

## 2026-12-09, context table and web of meanings (PC only)

Alan's idea: a table says what each number means, so the same cells work in a
different context by changing the table, and the links found between meanings
must not be lost when the table changes.

- One name per number (his choice). Names are accepted in the edge boxes and
  shown on outputs, history and waiting values. The cells still work on plain
  numbers: translation happens only at the edges (his choice).
- The web: each time a learning cell joins two values, the pair of names (an
  unnamed number is "#12") gains strength 0..7 and a lean from the sign of the
  result. It is kept by name, so changing the table does not touch it. Entries
  naming something no longer in the table are greyed and wake up if it returns.
- Saved with the setup as "context" (names and web). Forget links clears the web
  but keeps the names. The web has no fading yet.
- Not yet: the web does not steer anything; it records. Whether cell links
  should be keyed by meaning rather than by side is the open design question.

### The web now starts links (same day)

A learning cell that meets a pair of values for the first time starts its link
from the web's strength and lean for those two names, instead of from zero. So a
cell that was wiped, moved, or sits in a new grid inherits what other cells (or
an earlier session) found. A pair the web has never seen starts from nothing.
Seeding is for joins only, and the web is still not faded. A map of connections
(names on a ring, line thickness = times met, green/orange = lean, dashed grey =
waiting for its name) sits above the web table.

### Web fading, seed cap (same day, opt-in)

Two settings in the Context panel, saved with the context. *Web fades after N
joins*: a link not used for N other joins loses 1 strength, at 0 it is removed;
links waiting for their name do not fade. *Seed at most N strength*: a cell link
started from the web begins with no more than N strength. Defaults (0 and 7) keep
the earlier behaviour. Test: the old context said door-then-key is strongly
positive; the table then swapped the numbers so it gives a negative; with the cap
at 2 the cell link starts at 2, and each contrary use takes the lean down by 1.
Hex-N comparison and next steps: docs/hexn-ideas.md.

### The web changes where traffic goes (step 1 of docs/hexn-ideas.md)

Day one: a learning cell sees door-then-key five times. Day two: the cells are
new (links wiped) and one pair arrives. With the web carried over the cell turns
it clockwise at once (out of W and S); without the web the same pair goes
straight (E and S). The web is kept by name, so this also holds when the table
gives the same meanings different numbers (door = 30, key = 2). Loadable as the
example "web carries over"; Forget links removes the web and the pair then goes
straight.

Honest limit: this shows the web carries *what a cell learned* to a new cell. It
does not yet show the web doing better than a plain table of pair counts would,
because the cell still just steers on strength and lean. A better test is two
contexts that need different routing for the same names, with the matcher
choosing between them (next step in docs/hexn-ideas.md).

### The web is saved at set points, not live (Alan's idea, same day)

The cells keep a **live tally** per pair of names (what is being found now). The
**web** only changes at set points, and seeds are read from the web, not the tally:

- the button **Save to web now** (everything in the tally goes in);
- **automatically** when a pair's tally reaches a chosen strength (default 3),
  and again on each further use, so a run too fast to watch (a card) still
  captures it. 0 means only the button;
- when the **table is changed**, and when the setup is **saved to a file**.

Fading acts on the tally; a link that fades to nothing is forgotten from the web
at once, while a smaller strength only reaches the web at the next save point.
The web table shows "saved" and "live" side by side; unsaved pairs are dashed on
the map. Forget links clears both. Setting the save strength to 1 gives the
earlier live behaviour. Not done: nothing here is on the board; if the card runs
it, the tally would live in the cell RAM and the save point would be a command.

### Stored contexts and the matcher (step 2 of docs/hexn-ideas.md)

A **context** is a table plus a web, stored under a name (Store as). The **live
map** is the set of name pairs the linked cells have joined since it was last
cleared (the Hex-N "map": what fired in a run). The **matcher** compares the live
map with each stored web by overlap, shared pairs over all pairs between the two,
no weights, as Hex-N does, and marks a **best** only when it is strictly ahead
(an empty map or a tie gives no best). **Switch** (or Switch to best match) swaps
in the stored table and web; what was learned stays with the context it came
from, and a nameless current context with content is refused so nothing is lost.
The library is saved in the setup file with which context is in use.

Test: the traffic is door-then-key. In the "car" context (which knows door-boot)
the pair goes straight; after switching to the best match, "house" (which knows
door-key), the same pair turns at once. So the matcher chooses the routing.

Limits: overlap is by pairs only. Two contexts that use the *same* pairs with
opposite leans tie and the matcher cannot tell them apart; that would need lean
agreement in the score. The matcher runs when asked, not on its own; running it
every N joins is easy but would switch tables under a running job.

### Where the context lives when it goes to a card (2026-12-09, from reading the code)

Today the board holds only the rule table and, per cell, the learned links
(strength, lean, passed-over), all numbers. Names, the table of meanings, the
web, the live map and the stored contexts exist only in the PC program
(vm/session.py). That fits the design: translation is at the edges, so the card
never needs the table.

What would be needed to use them with a card, in order of effort:
1. Names at the edges in the host program: host/pairs.py takes `EDGE=VALUE` as
   numbers only, and its setup loader ignores the context. Small.
2. The web needs pair tallies, but a cell link is per route and the 'L' command
   only reads it. The host already replays the traffic in the simulator to check
   the board; the same replay can build the tally and the live map. No board
   change.
3. Seeding a card cell from the web needs a way to write a link's strength and
   lean. There is none: writing a linked entry makes the cell forget what it had
   learned. A new command (and a little cell logic) is needed.
4. Matching and switching are host-side and need nothing on the card as long as
   the rule set is the same in every context. If a context carries its own rule
   set (todo), switching means rewriting the rules.

Interfaces today: the simulator has the web front end (python3 -m vm.server,
--port, --no-browser) and the Session class in Python; there is no command-line
simulator. The board has command-line programs (python3 -m host.pairs, and
host.traffic).

### Steering by the pair's own link (setting, off by default)

A linked cell normally steers on the *route's* link (N then W), shared by every
pair of values that comes that way. With "steer by the pair's own link" the cell
asks, as two values meet, for that pair's tally (continuing from the web if the
pair is known) and steers on its strength and lean; the history shows the pair's
numbers. The tally is now counted at the moment of the join, not afterwards.
The route link is still kept; the seed cap applies to it, not to a pair's tally.

Same traffic both ways (4 x door-then-key, 6 x key-then-door, 2 x door-then-key;
0 straight, 1 clockwise, -1 anticlockwise):

    route: 0 0 1 1 | 1 1 1 0 -1 -1 | -1 0
    pair:  0 0 1 1 | 0 0 -1 -1 -1 -1 | 1 1

By the route, key-then-door was sent the wrong way three times (it borrowed
door-then-key's lean) and door-then-key was dragged to straight and back. By the
pair, each keeps its own direction and door-then-key is clockwise again at once.
The cost: a pair the web does not know has to earn its own strength (3 uses
here) before it steers at all. With the web knowing both pairs, the first
key-then-door already goes the right way. Not on the board: the card's cell
links stay per route, and a per-pair lookup would need names or a pair id in
the cell.

## 2026-12-09, pair links in a small per-cell table (simulator study, todo item 1)

Question (Alan): can the pair's own link live in a small LUT RAM in the cell,
using only the 8-bit values, without the cost or delay of a big table?

Model (`Grid.pair_slots`, off by default; `python3 -m examples.pair_slots`): a
direct-mapped table of K slots per cell. Two cheap hashes of the route and the
two bytes: one picks the slot, one is the tag kept to spot a different pair on
the same slot. Each slot holds tag + strength (3 bits) + lean (4 bits). On a
clash, "steal" lets the newcomer take the slot; "age" weakens the resident by 1
and the newcomer goes straight until the resident has faded to nothing. The
route link is still kept.

Results (mean of 6 random pair sets, 2000 joins, second half scored; each cell
is "right % when it steered / steered % of all joins"):

    every pair equally likely         4 pairs  8      16     32     64
    route link (today)                69/98    60/95  60/96  59/97  57/94
    16 slots, 8-bit tag, age          100/94   100/75 100/62 100/30 99/10
    32 slots, 8-bit tag, age          100/94   100/87 100/85 100/57 99/31
    16 slots, 8-bit tag, steal        100/93   100/68 100/56 100/24 99/7
    16 slots, 4-bit tag, age          100/94   100/80 98/64  95/35  90/17
    16 slots, no tag                  96/99    90/99  86/98  75/98  71/98

    3 in 4 joins from 4 hot pairs     4        8      16     32     64
    route link (today)                68/97    65/98  70/97  66/97  63/96
    16 slots, 8-bit tag, age          100/94   100/82 100/91 100/68 99/66
    32 slots, 8-bit tag, age          100/94   100/89 100/96 100/82 99/75

What it says:
- The route link steers almost every join but is right only 57 to 70% of the
  time (the shared-lean problem). A tagged slot is right about 100% of the time
  *when it steers*, and where it has no confident entry it goes straight.
- What the slot count buys is **coverage** (how often it steers at all). About
  half as many distinct pairs as slots keeps coverage near 75 to 95%; beyond
  that it steers less, never wrongly more. Skewed traffic (a few hot pairs, the
  likely real case) holds up much better: 16 slots covered 91% with 16 pairs.
- An 8-bit tag gives the same accuracy as the whole pair; 4 bits lets a few
  false matches through (90 to 98%). "age" beats "steal" on coverage with the
  same accuracy. No tag steers nearly always but blends pairs, so accuracy
  falls from 96% to 71% as pairs grow.
- Cost, as an estimate only (nothing synthesised): an entry is 8 + 3 + 4 = 15
  bits, so 16 slots is 240 bits per cell, about 4 of the Tang's RAM16 blocks
  per cell (+64 for 16 cells on top of the 400 of 648 now); 32 slots about 8
  per cell (+128). Reads are LUT RAM, the same kind the link RAM already uses;
  "age" needs no sweep. The extra clocks for hashing and tag compare are not
  measured. Tag and hash are simple enough for the host to compute, so the web
  could seed slots by writing entries at the same addresses.
- Found on the way: Forget links did not clear the table. Fixed, with a test.

Not done: a front-end switch for slots, per-slot fading, two-way slots, and the
synthesis and timing measurement (todo: size study).

## 2026-12-09, a full queue makes the sender wait (simulator, todo item 2)

Alan's suggestion: stop the drop, so a packet that meets a full queue is held
and tried again, tied to the clock. Done as a Grid setting `when_full`: "wait"
(now the default) or "drop" (the old behaviour; on the front end, "when full").

How it works: a packet for a full queue (and no partner waiting) stays suspended
and is tried again every tick, in its original order. A cell whose own output is
stuck takes nothing new, as in the hardware (`free = out_valid == 0`), so one
stall causes the next and spreads backwards; the simulator settles which packets
are held by repeating until no more are added. Edge values wait behind it. If
nothing can be taken at all, the grid is "stalled" (front end: STALLED; Grid.run
raises). Nothing is counted as lost; `waited` counts packet-ticks spent held.

How much changed:
- All 16 board jobs give identical outputs and losses in both modes (they never
  overfill a queue), so nothing existing moved.
- Overload (12 values on one side, queue depth 8, no partner yet): drop loses 4
  and returns 8 results; wait holds the extra 4, shows STALLED, and after the
  partners arrive returns all 12 in order, nothing lost (`python3 -m examples.full_queue`).
- The hardware cell and the simulator agree on 140 random cells in iverilog,
  including every refusal (tests/test_pair_rtl.py now treats "simulator holds
  the packet" as "hardware refuses").
- Old setups and examples with no setting load as "wait", the board's behaviour.

Still open: (a) the cascade (a stuck cell blocking its own inputs) follows the
hardware's handshake but has not been checked by a board-level RTL run; the board
jobs send one value and wait for idle, so none can overfill a queue. A real
overload job needs the host to send several values before waiting. (b) The board
queues 8 per group of sides, shared; the simulator queues per side, default 16.
Above 8 waiting values they differ. (c) Rings and sides that wait on each other
can still deadlock; the simulator now reports it instead of dropping silently.

Parked idea for the Kintex side (Alan, 2026-12-09): hold the table (and web and
stored contexts) in block RAM on the card, so it is quick to update and load;
after a reset the card reads its details from there, the host only streams data,
and all updates happen on the card. This would answer "host or card" for the
context by moving it to the card. See docs/todo.md.

## 2026-12-09, expiry: one number for the grid or one per cell (simulator, todo item 3)

Added `Grid.cell_expire` (a cell's own number replaces the grid-wide one; 0 =
never), saved with the setup, kept on resize, reported by the board check (the
board has no expiry yet). `python3 -m examples.expiry` compares the two on two
pair cells: each sees true pairs (a value, then its partner some arrivals later)
mixed with orphan values that never get a partner (30%). Cell A's partners come
0 to 2 arrivals later, cell B's 6 to 10.

- **Per cell wins by a lot.** Best single grid-wide number (16): 219 right out
  of 600. Each cell with its own (A = 4, B = 16): 411 of 600. Cell A's best
  number is hopeless for cell B and the other way round.
- **Expiry also unclogs cells.** With no expiry the orphans fill the queue and
  both cells stalled with 77 and 67 values held at the end (the stalled-array
  worry); with any expiry from 1 up, nothing was left stuck.
- **It is a sharp knob, not a smooth one.** With a constant delay of d arrivals
  the right number is exactly d + 2 and gives 300 of 300; one either side drops
  to about 10, and a few over to about 210. With varying delays no number is
  right for every pair, and the best case here was 65 to 71%. One orphan
  joined to the wrong partner leaves the real value waiting, so the next pair
  is misaligned too, and the damage carries on until something expires.
- **Width.** The best numbers here were 4 and 16, so a counter of 5 bits (0 to
  31) covers it; the sweep fell away past about 20.
- **Hardware, as an estimate only (nothing synthesised).** A waiting value
  carries a 5-bit stamp of the cell's arrival counter, which is enough because a
  stamp older than the limit is gone before the counter can wrap. Queues are
  first in, first out, so only the head needs checking: pop the head while it is
  too old. A limit register per cell (5 bits, loaded with the rules) costs about
  the same as one shared limit, so per-cell is nearly free. Popping several
  expired heads takes several clocks; the simulator pops them all at once.
- Arrivals-at-the-cell is also the natural unit: a quiet cell ages slowly in
  real time, a busy one quickly. Whether to tie it to the clock instead is item 4.


## 2026-12-09, tuning and fade tied to the passage of data (simulator, todo item 4)

Studies: `python3 -m examples.tuning` (steers-at, fade and lean range against a changing
context, noise and background traffic) and `python3 -m examples.lazy_fade` (fading without a sweep).

- **Passage of data, not the clock.** Fading already counts OTHER firings at the same cell and
  expiry counts arrivals; neither depends on ticks. That is the right unit: the simulator tick is
  not the board clock, and a clock-tied fade would change with how fast the host feeds data, so a
  slow feed would forget more. Keeping it tied to data means the same traffic gives the same result
  on the PC, the Tang and the Kintex.
- **Fade must be tuned against the traffic around the link.** With half the joins on other routes
  fade made little difference (72% right when steered at every setting but F=1). With 90% background
  traffic, F=1 or 2 with a steers-at of 5 or more never steers at all (0/0): the link loses
  strength faster than it gains it. Rule of thumb from the table: fade F should be at least the
  background firings between two uses of the link, divided by the strength still wanted. At 97%
  background a steers-at of 3 only works with F near 12 or none.
- **Steers-at (needed) barely matters on a clean link** (95% steered from 1 to 6) but costs
  coverage once fade is on: 1 to 3 is the useful range.
- **Lean range matters more.** The lean is the memory of which way the context says. Range -2..+1
  (2 bits) follows a context flipping every 20 joins (89/85 at 10% noise) and holds 96/91 at flips
  every 60; the full -8..+7 (4 bits) is slow (56/91 at flips every 20) but wins when the context
  hardly changes and noise is high. -1..0 (1 bit) is always right when it steers but steers only
  about half the time. Suggested: 2 or 3 bits, and make the range a setting, since it is the
  "how fast do I follow a change" knob.
- **Fade needs no sweep.** A lazy form gives exactly the same strengths as the sweep in every
  random run (0 differences in 2000 per F): the cell keeps one firing counter, each link keeps the
  counter value when last used, and loss is (counter - stamp - 1) // F when the link is next used or
  read. Costs one counter per cell and a stamp per link, removes the ~20-clock busy sweep. A 5-bit
  counter matched in every run at F=2 (4 bits: 25 of 500 mismatches, 3 bits: 221): a link idle
  for a whole wrap looks fresh. A wrap guard (clear the link if gap is near the maximum) is cheap.
- Decision for the card: fade tied to firings at the cell (data), lazy stamp, 5-bit counter.
  Open: stamp storage per slot (5 more bits next to the 15-bit slot entry), and whether the lean
  range becomes a per-cell register.

## 2026-12-09, fair turn between ports (simulator, todo item 5)

Study: `python3 -m examples.port_turn`; option `Grid(port_turn="fixed" | "rotate")`, default fixed.

- Alan's warning is confirmed. With the same two values arriving together at one cell (N=10, W=3,
  first minus second), fixed order gives 7 every time. Rotating the starting port one place per
  tie gives 7, 249, 249, 249, 7, 249, 249, 249: the answer now depends on how many ties the cell has
  had before, not on the data.
- On a 5x5 grid of order-sensitive (subtract) pair cells fed from all four edges, rotating changes
  42% of the output values compared with the fixed run at 1 value per tick, and 90% at 4 or more.
  Ties are common: about 30 cell-ticks in 60 ticks at 1 per tick, 270 at 4 per tick.
- Rotation is still exactly replayable (same input, same output) but it is not predictable from
  the data alone, so a user can no longer reason "these two values, this answer".
- Fixed order is unfair in principle but in the simulator costs nothing: a cell takes every
  arrival in a tick, so no port can be starved, and suspended values still go first when a queue is
  full. Fairness only matters if the real cell takes one arrival per clock. That is a board question
  (does the arbiter in aether_pair_cell.v take one per clock, and what does it prefer?).
- Recommendation: keep fixed order as the rule, and say it is part of the definition of the
  system (the tie-break is N, E, S, W). If a card arbiter must take one per clock, make its
  priority the same fixed order. If fairness is wanted for load reasons, tie the rotation to the
  data (e.g. which port was served last by a value-independent count), accept that it is a
  different, less predictable machine, and make it a switch that is off by default.
- Open: check what the RTL does on a simultaneous arrival, and whether the simulator and RTL tie-break agree.

## 2026-12-09, what makes an array stall (simulator, stalled-array item, first step: causes)

Study: `python3 -m examples.stall_causes`: 300 random 4x4 grids per row, 40 values in from the edges, small queues, wait-when-full.

- **A stall needs a full queue.** Queue depth is the biggest lever: 300 of 300 grids stall at depth 1, 298 at 2, about 210 at 4, 2 at 8. A queue that never fills never holds anything.
- **Starved of input is the main root cause.** Most held values sit at a cell whose partner side has
  nothing coming ("silent": a neighbour faces that side but nothing is sent there, or "edge": only the
  host could supply it). One side gets more values than the other, its queue fills, and the sender
  behind it waits for ever. Counts at depth 2, all at once: 96 edge, 1694 silent, 706 blocked.
- **Clashes cause the spread, not the start.** Putting the same 40 values in all at once gives long
  "blocked" chains (a held cell holding up the cell behind it: 706 at depth 2) and grids with a ring of
  waiting cells (77 of 298). Putting them in one per tick gives 0 blocked and 0 rings; the stalls
  that remain are the single starved cells. The stall count is about the same either way, so clashing
  inputs do not start a stall, they turn one starved cell into a stalled region.
- **Rings are not needed.** A feed-forward grid (inputs N and W, outputs E and S, no loop) still stalls
  (284 of 300 at depth 2) with no ring, just starvation plus blocked chains.
- **Expiry does not cure these.** With depth 2 and the same 40 values at once, expiry 2, 4, 8 or 16
  leaves 298 of 300 still stalled. Reason, from the code: expiry counts arrivals the cell has taken,
  and a stalled cell takes none, so its count never reaches the limit. (The earlier expiry study
  unclogged cells because arrivals were still being taken.)
- Implication: a give-up has to count something that still moves while the cell is stuck: the
  attempts to deliver (each tick a value waits), or arrivals offered, not arrivals taken.

## 2026-12-09, in/out count and a watchdog as stall detection (simulator, stalled-array step 2)

Study: `python3 -m examples.watchdog` (watchers only, nothing in the grid changes). Idea from Alan: a simple in/out count plus a watchdog timer, like the sentinel system in UniCell, as the start of error detection.

- **Watchdog on a held value works.** A cell is flagged when a value has been held waiting to get in and the cell has taken no arrival for W ticks. On 300 random grids (depth 4, 40 values at once, run on after the stall so the rest of the array keeps working) it caught every grid that ended with values stuck (211 of 211) with 0 false alarms at W=2, 5 or 10, and the first flag came W ticks after the start of the quiet period. It also catches a stalled part while the rest still runs, which a whole-grid deadlock flag cannot.
- **W has to be longer than a legitimate wait.** W=1 raises false alarms (a value held for one tick is normal when a partner is a moment late: 51 of 89 healthy grids at depth 4, 144 of 298 at depth 8). With the feed slowed to one value every 3 ticks, W=2 gave 0 to 2 false alarms in 300 and W=5 the same, so a few legitimate waits are longer than 5 ticks. W should be set per cell like expiry, and counted in passage of data or clock; it is a setting, not a constant.
- **The in/out count is an orphan detector, not a stall detector.** Flagging a cell when one side holds C or more values with no partner side fired on every stuck grid but also on 76 to 89 of the 89 healthy ones (values left unmatched at the end of a run are normal for these random rules). Use it as a report ("unmatched values at cell X side Y, count n") when a run settles, and as an early hint, not as the alarm. Combined with a held value on the same cell it names the root: cell, side, how many queued.
- **Names the cell.** The watchdog flag carries the cell and the held side, so the host can show where the stall is, and a later give-up (drop and count the oldest held value) can be triggered from the same counter.
- For the card: the sender already holds out_valid while in_ready is low, so the watchdog is one small counter per cell input side that counts clocks while out_valid and not in_ready, reset on any accepted arrival, flag on reaching W. Not built; the sentinel design in UniCell should be looked at first so Aether reuses it rather than inventing another.

## 2026-12-09, watchdog and error flags built into the simulator (stalled-array step 3)

Alan's decision: put the watchdog into the design; false flags are fine, they go to the host as error codes and the host corrects them.

- `Grid(watchdog=W)` and `Grid.cell_watchdog[(x, y)]`: a cell that has had values held for it and taken nothing for W ticks raises one flag, code E_HELD (1), with tick, cell and the held sides. 0 is off (default). It only reports, the run is identical with it on or off (tested). One flag per quiet spell; taking an arrival re-arms it.
- When the whole grid deadlocks (nothing can ever move) every held cell is flagged at once if its watchdog is on; no need to wait out W. The Session stops stepping on a deadlock, so this is how a whole-grid stall gets its flags.
- E_ORPHAN (2): values still queued with no partner when the run settles; shown by the front end as "unmatched values left" (a report, not a stall).
- Session: set_watchdog(ticks) / set_watchdog(ticks, x, y), clear_errors(), state() has watchdog, cell_watchdog, errors [tick, code, x, y, sides], orphans; saved and loaded with setups, kept across resize. Server paths /watchdog and /clearerrors. Front end: watchdog field next to expire (applies on change, no Apply press), a flag list with Clear flags, unmatched-values line. Board check says the board has no watchdog yet.
- Not done: the give-up action (drop and count a held value, triggered by the watchdog), the RTL counter, error codes on the board's link, how the host's existing error-code scheme (UniCell) maps to these two codes.

## 2026-12-09, the watchdog is a scanner (Alan's decision), simulator

Alan's design: one scanner runs the timer side, the cells do not. A cell only (1) shows that it is blocked (the sender's out_valid held, in_ready low, which exists already) and (2) sets a "took data" bit whenever it takes an arrival. The scanner visits one cell per tick, round and round; on a visit a cell that is blocked with no data taken since the last visit gets a strike, anything else clears its strikes (and its flag); at W strikes it is flagged with the held sides. W is in laps of the scanner (4x4: 16 ticks a lap). The strikes live with the scanner, not in the cells.

- `Grid(scan=True, watchdog=W)`; the Session now uses it (the exact per-tick version stays as `scan=False` for study). A stalled grid keeps ticking until the scanner has flagged every blocked cell, so the host still gets its flags after a whole-grid stall.
- `python3 -m examples.scanner`, 300 random 4x4 grids per row: every stuck grid was flagged (211 of 211 at depth 4, 2 of 2 at depth 8) at W=1, 2 and 3 laps; false alarms 0 on 89 and 298 healthy grids, with one false flag at W=1 on the slow feed (one value every 3 ticks). Time to first flag: about a lap and a half to two laps for W=1 on a fast feed (22 ticks), plus 16 ticks per extra lap.
- Because a cell has to be blocked AND have taken nothing across a whole lap, the scanner is steadier than the per-tick watchdog (which false-flagged at W=1). W=1 lap is a good default.
- Cost on a card, estimate only: per cell one "took data" bit (set by the cell, cleared by the scanner), plus one shared scan pointer and a strikes store of a bit or two per cell in the scanner. Growing the array lengthens the lap, not the cell logic.

## 2026-12-09, what the scanner watchdog costs in a real build (4x4 pair board, Tang Nano 20K)

Open flow (yowasp yosys + nextpnr-himbaechel, `synth_gowin -nowidelut`, 27 MHz constraint), synthesis and place and route only, nothing loaded on a card. Same seed, same 4x4 pair board, with and without `WATCH=1`:

| | LUT4 (of 20736) | ALU | DFF | RAM16 (of 648) | Fmax (27 needed) |
|---|---|---|---|---|---|
| Pair board now (links, fade, queues) | 11362 | 1810 | 2111 | 400 | 51 MHz |
| plus scanner watchdog | 11654 | 1858 | 2204 | 400 | 51 MHz |
| difference | +292 (2.6%) | +48 | +93 | 0 | none |

- About 18 LUT4 and 6 flip-flops per cell. More than the 1% I estimated (about 160 LUT4): the scanner is small (flag, progress and strike bits, a 4-bit pointer, a 15-bit divider), but the board also gained three commands (D set, F read flags, X clear) and a 3-byte reply, and each cell now exports two wires. No RAM, no clock speed lost.
- Built: `fpga/aether_watch.v` (the scanner), `waiting` and `took` outputs on `aether_pair_cell`, board commands `D limit shift`, `F` (-> `f` lo hi, one flag bit per cell), `X`; `WATCH` parameter (default 0, so the existing board is unchanged); `WATCH=1 fpga/build_tang.sh pair`.
- `limit` 1 to 3 laps, `shift` 0 to 15 so one visit every 2^shift clocks. On a card a lap at shift 0 is only 16 clocks, far shorter than a legitimate wait for a neighbour, so the useful shifts are about 8 to 12 (a lap of 0.1 to 2.4 ms at 27 MHz); the simulator's tick-per-visit setting is shift 0 and is a different scale. The first setting to try on the card is limit 2, shift 10 (about 1.2 ms to a flag).
- Tested in iverilog: the module alone (blocked cell flagged after its laps, busy cell never, off, slow scan, clear) and on the board with a real stall: nine values into one side of a pair give flag bit 0, three values give none, and the build without the watchdog gives none. The rest of the board and cell tests still ran against the changed cell (see the test run).
- Not done: host code (a `watch()` call and mapping flag bits to error code E_HELD with the cell), the give-up action, picking limit and shift on a real card.

## 2026-12-09, can an ordered web pick the context? (simulator, first step of the LLM side-helper road map)

Alan's aim: Aether as a side helper to an LLM, which sends batches of tokenised values and gets contextual detail back; the real work is filling the tables automatically. First pieces:

- `vm/ingest.py`: table of meanings from the commonest tokens (255 at most, 8-bit values), and the web from windowed ordered-pair counts: strength 1..7 on a log scale of the count, lean -8..+7 from which order of the pair is commoner. Same shape as Session.web.
- `python3 -m examples.context_task`: controlled test with made-up language (6 contexts, 60 shared words, each word followed by 3 favoured successors; streams are walks with random words mixed in). Only about the mechanism, not about real language.
  - Words alone (bag) are poor because the contexts share a vocabulary: 33 to 90% depending on stream length.
  - Ordered pairs (what the Session matcher scores) reach 96% on 3-word streams and 100% from 8 words with no noise; with 40% random words, 68% at 3 words, 95% at 8, 100% at 20. Unordered pairs are only 3 to 7 points behind, because with random graphs the company of two words already says a lot.
  - **The direction itself:** two contexts with the same word pairs and opposite direction: ordered pairs 99 to 100% (94 to 100% with 30% noise) against 56 to 87% for unordered pairs and 63 to 80% for words. Shuffling the stream drops ordered matching to about 50 to 40%.
  - **Cost of the small web:** the 3-bit strength and lean web (weighted ordered pairs) matches full-count naive-Bayes on word pairs in every row (within 1 to 2 points), so the quantised web loses almost nothing here.
- What this shows and does not: the order-sensitive web does what it is meant to on a task built to need order, and the small numbers are enough. It does not show value on real language, where the reference to beat is a plain bigram or embedding method; the next test needs a real corpus (to be attached by Alan, as the sandbox cannot download one) and a real question such as which stored context a stream belongs to.

## 2026-12-09, the same question on real text (Alan's attached book; counts only, no text kept)

`python3 -m examples.real_corpus BOOK.txt` on Ben Klemens, "Modeling with Data" (pdftotext of the file Alan attached, about 166,000 words; the book itself is not in the repository and the script prints only counts). Each chapter is a context (C, databases, matrices and models, graphics, distributions, linear projections, hypothesis testing, maximum likelihood, Monte Carlo); first 70% of the pages train (names from the commonest tokens, web from vm/ingest.py), last 30% are cut into streams of 5 to 80 words; a table holds at most 255 meanings (64 also tried) so other words are skipped, as on the card.

- **Nine chapters, 11% is guessing:** best method on every row is plain naive Bayes on word counts: 26% (5 words) to 46% (80 words). The ordered-pair web as the Session matcher scores it (shared pairs over all pairs) is 17 to 38%; the weighted web (pair strength and lean) 20 to 40%; full-count bigram naive Bayes 19 to 41%. So on real topic text order adds nothing over words, the weighted 3-bit web comes close to full-count bigrams, and the shared-over-union score is the weakest way to use it.
- **Four coarse contexts (C, databases, graphics, statistics), 25% is guessing:** bag NB 55% at 5 words rising to 93% at 80; ordered 36 to 71%; unordered 36 to 68%; bigram NB 38 to 70%. A 64-word table loses little (88% at 80 words for bag NB).
- **The weighted web gets worse with longer streams on the coarse test** (53% at 80 words, down from 49 to 50 earlier rows): its score is a plain sum, so it favours the context with the biggest web (the statistics group, five chapters). The score needs dividing by web size (or a probability form), which also applies to the matcher's "shared" count. To fix.
- **What this says:** for "which topic is this stream from" a bag of words is the right tool and order does not help; the order-sensitive web earns its place where direction carries the meaning (the mirrored test, where bag methods were near guessing), for syntax-like structure, and for steering within a context, not as a topic classifier. Matches the small-table limit too: 255 meanings of an 8-bit value already carries most of the topic signal.
- **Caveat:** one technical book, chapters of one author about overlapping subjects, a crude tokeniser, 70/30 split by page. Not a general result.

## 2026-12-09, fiction against technical text, style words only (counts only; Gutenberg text, public domain)

`python3 -m examples.author_test NAME=file[,file] ...`: Grace Aguilar, "The Mother's Recompense" (Project Gutenberg, two volumes: volume 1 trains, volume 2 tests; 110k and 107k words) against the technical book (70/30 split). Only two contexts, very different, so this checks the tool and the size of the effect, not authorship.

- Table of the 255 commonest tokens (names and subject words included): word counts (bag NB) 93% at 5 words, 99% from 20; ordered web 85% to 99%; weighted 92 to 99%; full-count bigrams 89 to 99%.
- Table of the 255 commonest tokens shared by both texts (names and subject words dropped, so style and general vocabulary): bag NB 81% at 5 words, 89% at 10, 95% at 20, 99% at 80. Weighted web 83, 90, 97, 99; full-count bigrams 79, 91, 97, 99. Order gives about 1 to 2 points over words at 10 to 20 words and none beyond; the Session matcher's shared-over-union score is the weakest (74 to 96%; the plain overlap of words is at chance, 50%, because both texts use the same shared words).
- Reading: even with subject words removed, fiction against technical prose is mostly a word-frequency difference, so order adds little. The author test (several fiction authors, train on one book, test on another) is the one that can show more; it needs at least two more authors from Alan.

## 2026-12-09, four old English authors, style words only (Gutenberg text, counts only)

`EQUAL=1 N=1000 python3 -m examples.author_test ...`: Aguilar (The Mother's Recompense, two volumes), Kipling (The Jungle Book), Defoe (Robinson Crusoe), Dickens (David Copperfield); each cut to the same 36,642 training words and 15,704 test words, 1000 streams per author per length (4000 trials a cell, about 0.7 points of noise). Guessing is 25%. Aguilar trains on volume 1 and tests on volume 2; the others split one book 70/30, so their test text shares a story with the training text (names are mostly removed by the shared-words table).

- Table of the 255 commonest tokens shared by all four authors (names and subject words dropped):

| stream words | bag NB | ordered web (matcher score) | weighted web | full-count bigrams |
|---|---|---|---|---|
| 5 | 43% | 38% | 43% | 42% |
| 10 | 51% | 44% | 50% | 49% |
| 20 | 58% | 52% | 58% | 56% |
| 40 | 65% | 58% | 66% | 67% |
| 80 | 73% | 70% | 76% | 77% |

- Order starts to pay from about 40 words: the weighted 3-bit web and full-count bigrams are 3 to 4 points ahead of word counts at 80 words (76 and 77 against 73), level at 20, and no better below. The gain is real but modest. The weighted 3-bit web again loses almost nothing against full counts. The Session matcher's score (shared pairs over all pairs) is 3 to 7 points behind everything else and is the thing to fix.
- With the commonest-tokens table (names and subject words in, one run of 800 trials) word counts win outright (82% against 71 to 82% at 80 words): subject words carry more than order, as before.
- Limits: one book per author for three of the four (same story in train and test), authors from different decades and styles, one tokeniser.

## 2026-12-09, author test across different books (Gutenberg text, counts only)

`EQUAL=1 N=1000 python3 -m examples.author_test Aguilar=v1,v2 Kipling=jungle_book,kim Dickens=copperfield,two_cities`: three authors, each trained on one book and tested on a DIFFERENT book by the same author, then the reverse. Equal amounts of text per context (52,346 words one way, 106,614 the other), 1000 streams per author per length (3000 trials a cell, about 0.9 points of noise), guessing 33%. Table: the 255 commonest tokens shared by all three authors (names and subject words dropped). The Defoe file attached for Moll Flanders was the LibriVox audio-reading page (3,664 words of licence text, no novel), so Defoe is left out of this run.

| stream words | train short, test long: bag NB / weighted web / full bigrams | train long, test short: bag NB / weighted web / full bigrams |
|---|---|---|
| 5 | 46 / 46 / 46 | 51 / 50 / 50 |
| 10 | 52 / 53 / 53 | 55 / 56 / 56 |
| 20 | 56 / 58 / 58 | 61 / 62 / 60 |
| 40 | 59 / 62 / 65 | 67 / 69 / 70 |
| 80 | 65 / 71 / 72 | 72 / 77 / 79 |

- Order helps, and it holds when the test book is not the training book: at 80 words the weighted 3-bit web is 5 to 6 points ahead of word counts and full bigrams 7 points ahead, in both directions; at 40 words 3 to 6 points; at 20 words level; no gain below. Stronger than the same-book split (3 to 4 points at 80 words), so the earlier result was not an artefact of shared story.
- The weighted web is within 1 to 2 points of full-count bigrams; the Session matcher's shared-over-union score trails by 3 to 12 points and should be replaced.
- Limits: three authors; style differs also by decade; Kim and The Jungle Book are both Kipling but differ in form; the ordered gain is modest (a few points) and appears only from about 40 words, so it matters for long streams, not for single pairs.

## 2026-12-09, four authors across different books, with the real Moll Flanders text

Same test as above with Defoe added (Robinson Crusoe and the full Moll Flanders text, 141,359 words, which replaced the placeholder audio-reading page). Four authors, each trained on one book and tested on a different one, then reversed; equal text per context (52,346 and 106,614 words); 1000 streams per author per length (4000 trials a cell, about 0.8 points of noise); guessing 25%; shared-words table.

| stream words | train short, test long: bag NB / weighted web / full bigrams | train long, test short: bag NB / weighted web / full bigrams |
|---|---|---|
| 5 | 39 / 39 / 39 | 43 / 43 / 42 |
| 10 | 43 / 44 / 44 | 46 / 46 / 47 |
| 20 | 47 / 49 / 50 | 55 / 55 / 57 |
| 40 | 52 / 56 / 57 | 60 / 58 / 65 |
| 80 | 56 / 63 / 66 | 66 / 64 / 73 |

- Full-count word pairs beat word counts from 20 words on in both directions: +3 at 20, +5 to +7 at 40, +7 to +10 at 80. The effect is steady across three runs (three authors both ways, four authors both ways).
- The 3-bit weighted web follows when trained on the shorter book (63 against 66) but falls behind when trained on the longer book (64 against 73 at 80 words, and below word counts at 40 and 80). Its score is an unnormalised sum, so a context with a bigger web (more training text) gets more points; that is the flaw already on the todo, and this is where it shows. The fix (normalise by web size or use probabilities from strength and lean) matters more than the earlier tests suggested.

## 2026-12-09, a score that does not favour a big web (`vm/scoring.py`)

`web_score`: turn each pair's strength back into a rough count (2 to the strength minus 1), score the stream as a log-likelihood out of the context's total, with a small smoothing for unseen pairs. A context with a bigger web spreads its probability over more pairs, so size gives no free points. Same four-author cross-book test (3-bit web only, no counts kept), 4000 trials a cell:

| stream words | train short, test long: weighted sum / web NB / full bigrams | train long, test short: weighted sum / web NB / full bigrams |
|---|---|---|
| 20 | 49 / 49 / 50 | 55 / 57 / 56 |
| 40 | 56 / 54 / 57 | 59 / 63 / 64 |
| 80 | 63 / 61 / 66 | 64 / 72 / 73 |

- The collapse is gone: trained on the longer book, 80 words now 72% against 64% (full counts 73%, word counts 66%). Trained on the shorter book it is 61% against 63% for the old sum (full counts 66%), so with little training text the log-scale quantising of counts costs a few points. Overall the 3-bit web with this score gets within 1 to 5 points of full-count bigrams, and is 4 to 6 points ahead of word counts at 80 words in one direction and 5 behind in the other.
- Session.match still uses shared-over-union; replacing it with this score (and a "no clear best" margin) is the next change, to be agreed because it changes what the Switch to best match button does.

## 2026-12-09, the matcher now uses the normalised score

`Session.match()` ranks stored contexts by `vm/scoring.web_score` of the live map instead of shared pairs over all pairs. Each context gets a `score` (log-likelihood, higher is better); `shared` and `union` are still reported. A context is marked best only if it holds at least one live pair and leads the runner-up by `MATCH_MARGIN` = 2.0 (about 7 to 1), so a tie or a close call marks nothing and "Switch to best match" says so. The page's library table now shows "live pairs known" and the score. Tested: ties and small leads give no best, a clear lead does, a bigger web gets no free points, the old example still picks the right context. 86 tests in the quick files pass; the long board and RTL tests are unaffected (no sim or RTL change).
- Behaviour to know: the score compares how concentrated each web is on the live pairs, so a tiny web that holds only the live pair scores well against a big web that holds it among many others. That is the right way round for "which context explains this", but a context with very little stored will win on a few pairs; the margin and the live map size are what guard against that, and the margin may need tuning on real use.

## 2026-12-09, set file formats and a first batch job

`vm/jobs.py` (context, job and reply files), `vm.ingest` as a command (text -> context file), server routes and page buttons; see docs/formats.md. 17 new tests (formats refused with reasons, frozen jobs independent of stream order, the session left untouched, learning stored back, inline context, server round trip).
First real-size run (not in the repo): Jungle Book and Robinson Crusoe, one shared 200-word table, a web per book from the first half, 40 streams of 60 words from the second half, through the 4x4 learning grid: 33 of 40 right by top score, 0.5 s for the batch, none stalled or unfinished, about 24 of 60 tokens per stream not in the table (dropped). Same ballpark as the host-side author tests.
- Problem found: the "clear best" flag is not a confidence. All 40 streams were called clear best, including all 7 wrong ones, and the lead per pair does not separate right from wrong (wrong calls show up at leads of 0.2 and of 1.8 per pair). The margin is a likelihood ratio under the model, which two webs of different size and spread both overstate. Needs calibrating before anything relies on it (held-out streams, or lead scaled by the web sizes).

## 2026-12-09, the command line on the real card

Pair board bitstream from 8 Dec (no watchdog), `card connect` then the learning-link example with N1=9,9,9 W1=4,4,4 and `card check`: the card's outputs (E1 5 5, S1 5 5 5, W1 5) and its one learned link (cell 1,1, NW, strength 3, lean 3) are the same as the simulator's. First run timed out because that build never answers the flag read; the card now probes for it on connect and skips the watchdog calls when it is absent. Not yet tried on the real card: the stall path and the flags (needs the WATCH=1 build).

## 2026-12-09, calibrating "clear best"

Problem (from the first batch run): the clear-best lead did not follow accuracy. On three authors, streams from a later book than the contexts were built from (shared 200-word table, through the cells; examples/calibrate_test.py): the raw lead was no guide (right by lead quarter, weakest to strongest: 47, 58, 51, 53% at 60 words; 44, 73, 76, 60% at 200 words). Cause: each context's score sits above or below the others by habit (web size and spread), so a lead often just measures that habit.
Fix: calibrate on labelled held-out streams. (1) Take each context's offset off its score (mean of score minus the row mean, per true class then averaged, so classes with more streams do not skew it). After that the strongest quarter is much more reliable (78% at 60 words, 96% at 200 words, against 53% and 60% before). (2) Set the lead needed from the calibration streams: the smallest lead at which at least 90% of the calls at or above it were right (over at least 5 calls). If no lead gets there, no clear best is called at all.
Result with the commands (Kipling, Dickens, Defoe; contexts from one book each, 60 + 60 held-out streams of 200 words per author from the first half of a second book for calibration, the same from the second half as an untouched test): calibration streams 62% right as scored, 67% after offsets; lead 31.8 gave 91% right on 75 of 180 calibration streams. On the test streams: 118 of 180 right overall (66%); clear best called on 87, right on 76 (87%). So a call now means about 87% right (target 90%, a little optimistic because the threshold was picked on the same streams that set it), against 66% for the plain top score. At 60 words few streams reach a usable lead (3 of 180 at the 90% target): short streams stay hard.
- Caveat: three-way different-book author tests are hard (52 to 66% as scored), so these are small numbers of a hard task; the point is that the flag now follows accuracy, not the accuracy itself.

## 2026-12-09, correction: "frozen" jobs were not frozen

Found while putting jobs on the card: with learn false the cells still counted pairs in the job's copy of the session, and a pair seen three times in one stream was saved into the web of the context the job named (the "save to web at strength 3" rule), which then scored that same stream. That favoured the named context. Frozen jobs now switch the save point and web fading off, and a test checks the scores do not depend on which context the job names.
Numbers corrected by rerunning: Jungle Book against Robinson Crusoe, 40 streams of 60 words, 31 of 40 right by top score (33 before). Three-author calibration, 200-word streams: calibration streams 65% right as scored, 68% after offsets, lead 30.7 gave 90% right on 83 of 180; on the untouched test streams 119 of 180 right overall (66%), clear best called on 94 and right on 80 (85%) against the 90% target. At 60 words no lead reached 90% on the calibration streams, so no clear best was called (the test: 106 of 180 right overall, 0 called). The earlier figures in the previous entry (87% on 87 called) came from the biased version; the conclusion stands, that a call now means clearly more than the plain top score (85% against 66%), and that short streams do not carry enough to call.

## 2026-12-09, jobs and calibration on the card

`run_job` and `calibrate` take a card (the same commands with `target card`). On the card a stream goes in as the earlier value and the later value of each adjacent pair, one packet at a time, with the rules sent fresh for every stream (which also starts the board's links fresh). The board does not report which pairs met, so the live map is the adjacent pairs of the stream; a pair's strength and lean in the reply are then the web's own, not what the cells made of it. Scores, best and unknown tokens match the simulator's (tested against a stand-in for the board; not tried on the real card). A learning job is refused on the card: without the pairs and answers the web cannot be counted.

## 2026-12-09, the watchdog and a stall on the real card

Pair board built with WATCH=1 (51 MHz against 27 needed), loaded on the Tang. `card connect` reports the watchdog as present. With one cell (0,0) holding an add rule on N and W, `watchdog 2` and ten values sent on N0 (no partner on W): the board took 9, answered busy on the 9th (queue of 8 plus the one in the cell), the host stopped sending ("stalled after 9 values, 1 left queued"), and the board's watchdog flagged exactly cell 0,0 (shown as E1). So the full path works on hardware: the scanner flags a blocked cell, F reads the flag, the host shows it as an error code. Shown "tick 0" is only because the card has no tick to report.

## 2026-12-09, jobs and calibration on the real card

examples/card_job_test (made-up language, three authors, 40-word table), pair board with WATCH=1, 4x4: calibration on 45 streams of 30 words took 35.7 s, 21 test streams 16.6 s (792 ms a stream, 29 pairs, so about 27 ms a pair: one packet and one answer round trip each, plus the rules reloaded per stream). The card and the simulator agreed on all 21 streams (scores, best, unknown tokens), and calibration gave the same lead (74.16) on both. The simulator does a stream in about 3 ms, so the serial link makes the card about 250 times slower here; a 180-stream calibration of 200-word streams would take about 12 minutes on the card.
The first attempt failed with "bad reply to reset" at a reload between streams. After clearing waiting bytes before each reload (which waits 30 ms) it ran clean with no stray bytes counted, so leftover bytes were not the cause; the short pause is the likely reason it now works. Cause not confirmed.

## 2026-12-09, bursts on the real card

examples/card_job_test on the pair board: sending each stream as bursts (rules once per job, a reset per stream, up to 64 pairs and one Q per burst) took 2.2 s to calibrate 45 streams of 30 words and 1.2 s for 21 test streams (59 ms a stream), against 35.6 s and 16.6 s (793 ms a stream) one packet and answer at a time: about 16 times faster. Card and simulator still agreed on all 21 streams and on the calibrated lead (74.16). No stray bytes and no reset failure this time. The 59 ms is roughly 20 ms of wire time for the 232 bytes of a 29-pair stream plus a reset and a round trip; pipelining across streams would take most of the rest, a faster link the wire time. Expected for 180 streams of 200 words: about a minute and a half.

## 2026-12-09, a table for a whole vocabulary (the LLM side)

A table holds at most 255 meanings, so a tokenizer's vocabulary has to be mapped onto concepts. `vm.ingest.concepts_from` keeps the commonest words as themselves, groups the next ones (to the 4000 commonest) by the words that stand just before and after them (k-means, cosine, standard library, 3.7 s for a 125,000-word book), and sends everything else to a catch-all concept. Contexts carry the mapping in an `aether-context` of version 2 (aliases, other); jobs accept number tokens and answer `related` questions.
Experiment (host-side scoring, three authors, a context from one book each, held-out streams from a second book): top 200 words with the rest dropped 72% (194 of 270 streams of 200 words), one catch-all in place of dropping 70%, 100 own + 98 clusters + catch-all 75%; on a second set of streams 71%, 69%, 74%; at 60 words 62, 62, 62% and 63, 61, 66%. Consistent but small (a difference of 1 to 3 points is within the noise of 270 to 450 streams): mapping costs nothing and is probably a little better. A catch-all alone is slightly worse than dropping.
Through the real pipeline (CLI, cells, calibration; 180 streams of 200 words from a second book of each author): plain table 119 right (66%) with 37% of tokens meaningless, concepts 127 right (71%) with none; calibrated clear best 80 right of 94 called (plain) and 76 of 91 (concepts).

### Six books through the real CLI, calibrated (9 Dec 2026)
`TABLEOPTS=... LEN=... bash examples/books_calibrate.sh` (needs the six Gutenberg texts; GloVe 100d for vectors).
Contexts built from the first half of each book (one shared 200-concept table); calibration streams from the next
quarter, 360 test streams (60 per book) from the last quarter; clear-best margin calibrated to a 90% target.

| table | 200 words: top score right | clear best called / right | 60 words: top right | clear best called / right |
|---|---|---|---|---|
| plain top-200 | 205 (57%) | 93 / 67 (72%) | 165 (46%) | 6 / 6 |
| neighbour clusters | 224 (62%) | 116 / 86 (74%) | 178 (49%) | 19 / 12 |
| word vectors | 247 (69%) | 193 / 160 (83%) | 176 (49%) | 82 / 59 (72%) |

- Vectors give the best top-score accuracy at 200 words (+12 points over plain, +6 over neighbours) and by far the
  most clear-best calls (193 of 360), at 83% right.
- No table reached the 90% target on held-out books: the margin learned from the calibration quarter is optimistic
  for the test quarter (a 6-way task with 60 streams per class is a small calibration set). Treat the target as
  an aim, and read the right/called figure for the real rate.
- At 60 words vectors and neighbours tie on top score (176 vs 178); vectors call clear best far more often but at
  only 72% right, so short streams still give no reliable clear best.
- Together with the host-side test above: vectors help on topic-like tasks, not on author identification. Still a
  static GloVe stand-in; a real LLM's token embeddings are the thing to try next.

### Vectors from an LLM's own input embeddings (9 Dec 2026)
Qwen2.5-0.5B input-embedding table, word vector = mean of the pieces of " word" (`examples/dump_embeddings.py`; 12,865
words, 896 numbers, file kept on branch `vectors`). Same six-book calibrated CLI test as above, 360 test streams:

| table | 200 words: top right | clear best called / right | 60 words: top right | clear best called / right |
|---|---|---|---|---|
| GloVe 100d | 247 (69%) | 193 / 160 (83%) | 176 (49%) | 82 / 59 (72%) |
| Qwen input embeddings | 225 (63%) | 199 / 142 (71%) | 190 (53%) | 28 / 23 (82%) |
| neighbour clusters | 224 (62%) | 116 / 86 (74%) | 178 (49%) | 19 / 12 |

- Host-side test (600 streams, 200 words): Qwen 66%, neighbours 63%, random groupings 63-68%. So at 200 words the
  LLM input embeddings are no better than a random grouping and no clear gain over neighbour clusters.
- At 60 words they are the best of the three on top score (53%), but only 28 clear-best calls.
- Likely reason: a model's input embedding table is not trained to put similar words close together in the way
  GloVe is; meaning is built in later layers. Next to try: vectors from a deeper layer (average hidden states of each word in
  context), or a purpose-made sentence/word embedding model, before drawing a conclusion about "LLM embeddings".
- One model, one run, one seed: treat as a first look.

### In-context vectors from Qwen2.5-0.5B middle layers (9 Dec 2026)
`examples/dump_contextual.py`: each word's hidden state in sentences (200,000 pieces run, up to 8 occurrences per
word), layers 6/12/18, centred, scaled, PCA to 128. 8,803 of 12,865 words got a vector (the rest fall to the
catch-all). Same six-book calibrated test, 360 test streams:

| table | 200 words: top right | clear best called / right | 60 words: top right | clear best called / right |
|---|---|---|---|---|
| GloVe 100d | 247 (69%) | 193 / 160 (83%) | 176 (49%) | 82 / 59 (72%) |
| Qwen layer 18 | 237 (66%) | 71 / 62 (87%) | 181 (50%) | 42 / 30 (71%) |
| Qwen layer 6 | 228 (63%) | 150 / 119 (79%) | 185 (51%) | 51 / 38 (75%) |
| Qwen layer 12 | 225 (63%) | 91 / 80 (88%) | 176 (49%) | 42 / 32 (76%) |
| Qwen input table | 225 (63%) | 199 / 142 (71%) | 190 (53%) | 28 / 23 (82%) |
| neighbour clusters | 224 (62%) | 116 / 86 (74%) | 178 (49%) | 19 / 12 |

- Middle-layer vectors are no better than the plain input table and still below GloVe at 200 words (best 66% against 69%);
  differences between layers (225-237) are within what one run of 360 streams can show.
- Clear-best calls are more precise (87-88% right) but far fewer at layers 12 and 18.
- Not tried: a larger model, more text through the model, a purpose-made embedding model, and getting a vector for
  every word (a third are missing). Conclusion so far: word vectors from GloVe help on topic tasks; this small
  model's vectors are only roughly as good as neighbour clusters.

### Ceiling check: what the 255-concept table costs (9 Dec 2026)
`python3 -m examples.ceiling_test [VECTORS]`: six books, same 600 test streams as the embedding test (second half of each book),
trained on the first half; host side.

| method | 200 words | 60 words |
|---|---|---|
| naive Bayes, all words (no table limit) | 80% | 76% |
| naive Bayes, GloVe concepts | 68% | 62% |
| naive Bayes, neighbour concepts | 59% | 54% |
| pair web, GloVe concepts (what the card holds) | 72% | 64% |
| pair web, neighbour concepts | 63% | 57% |
| pair web, every word its own name | 20% | 27% |

- A plain word-counting classifier on the whole vocabulary gets 80% / 76%. The vector concept table plus pair web
  gets 72% / 64%: the table costs about 8 points at 200 words and 12 at 60.
- On the same concepts the pair web beats word counting (72 vs 68, 64 vs 62), so the order information the web
  holds is worth something once the vocabulary is squeezed to a table.
- The pair web with every word as its own name fails (20%, near chance for 6 books): with ~20,000 names and about
  350,000 training words per book most word pairs in a test stream were never seen. This is the reason for the
  concept table, and it means more text per context would help it (not tested).
- Gap to close: 8-12 points of accuracy, mostly at short streams. Candidates: better vectors/coverage, a bigger
  table (the name table is 8 bits, so not on today's card), links that skip a word.

### Three authors, several books each, plus writers no context knows (9 Dec 2026)
`TABLEOPTS=... bash examples/authors_calibrate.sh` (200-word streams; needs the Gutenberg texts). Contexts: Kipling =
Jungle Book, Just So, Puck (about 220k words); Dickens = Copperfield, Great Expectations, Christmas Carol, Drood (about
520k); Defoe = Crusoe, Moll (about 190k). Held-out books: Kim, A Tale of Two Cities, Sheppard (first half calibrates,
second half tests: 300 streams). Book 14 (an anthology, one story per writer): the Defoe (Mrs Veal) and Dickens (Boots at
the Holly-Tree Inn) stories are 60 extra in-set streams; the 11 other writers (Hogg, Irving, Hawthorne, Poe, Brown,
Stockton, Twain, Harte, Hardy, James, Stevenson) are 330 streams that no context knows. Story spans were cut by line
number, so each may include a few paragraphs of the editor's introduction.

| table | held-out books: top right (of 300) | clear best called / right | Book 14 in-set: top right (of 60) | out-of-set: clear best claimed (of 330) |
|---|---|---|---|---|
| plain top-200 | 182 (61%) | 95 / 67 (71%) | 25 (42%) | 52 (16%) |
| neighbour clusters | 180 (60%) | 123 / 86 (70%) | 50 (83%) | 68 (21%) |
| GloVe vectors | 188 (63%) | 161 / 117 (73%) | 48 (80%) | 120 (36%) |

- More training text did not lift author identification: 60-63% on whole held-out books, no better than the
  earlier smaller test (not strictly comparable: different held-out books; Sheppard is a 1724 pamphlet and Two
  Cities is unlike the Dickens trained on).
- Clear best is not safe against strangers. With a 90% target calibrated on the held-out books, a clear best is
  still claimed for 16-36% of streams by writers no context has seen, and most with the vector table (it calls
  more of everything). With no "none of these" class the matcher always has to name someone; the top score for
  strangers goes mostly to Defoe's context (his is the smallest, so its offset is the least reliable).
- The concept tables (neighbours, vectors) do much better than the plain table on the Book 14 stories (80-83% against
  42%), but that is 60 streams from two stories: a hint, not a result.
- Next: an explicit "none of these" test for clear best (calibrate its margin on out-of-set streams too), and per-author
  breakdown to see which pairs are confused.

### "None of these": calibrating clear best with strangers (9 Dec 2026)
`jobs.calibrate` now accepts truth `"none"` for a stream from outside the library; a clear best called on one is a wrong
call, so the margin it learns also holds back on strangers. (Also fixed: streams with exactly the same lead are now
counted together when a margin is searched; before, a tie could let a margin count only its right half.)
`STRANGERS=1 bash examples/authors_calibrate.sh`: calibration adds 165 stranger streams (first half of each Book 14
writer's story); the 330 stranger test streams are the second halves. Same three-author contexts, 200-word streams,
300 held-out-book test streams.

| table | calibration | clear best called / right (held-out books) | strangers claimed (of 330) | Book 14 in-set called / right |
|---|---|---|---|---|
| plain | authors only | 95 / 67 | 57 (17%) | 15 / 7 |
| plain | with strangers | 13 / 11 | 5 (2%) | 0 |
| neighbours | authors only | 123 / 86 | 50 (15%) | 10 / 10 |
| neighbours | with strangers | 23 / 7 | 3 (1%) | 0 |
| GloVe | authors only | 161 / 117 | 106 (32%) | 20 / 17 |
| GloVe | with strangers | 9 / 9 | 2 (1%) | 0 |

- Calibrating with strangers works as intended: the claim rate on writers nobody has seen drops from 15-32% to 1-2%.
- The price is that clear best almost disappears: 9-23 calls out of 300 in-set streams, because a lead big enough to
  hold back strangers is rarely reached by a 200-word stream. With these contexts, "this is clearly X" and
  "this is nobody we know" cannot both be answered from one lead.
- Top-score confusion (same for every calibration; GloVe table): Kipling right 83 of 100, Dickens 43 of 100 (34 go
  to Defoe, 23 to Kipling), Defoe 62 of 100 (29 to Kipling). Dickens is the weak context: its held-out book (Two
  Cities) is a historical novel unlike the Dickens it was built from; Defoe's context takes a third of everyone's streams.
- Strangers' top score goes mostly to Defoe (155 of 330 with GloVe), which suggests a context built from less text
  scores high on anything. Needs a per-context prior, or an explicit "other" web built from many authors.

### A "none" context and offsets from strangers (9 Dec 2026)
`bash examples/none_of_these.sh` (TABLEOPTS, NONECTX=1, SOFF=1). Three author contexts as before. Strangers: all eleven other
Book 14 writers (calibration from the first halves, 165 streams; test on the second halves, 330) and Aguilar's two
volumes (200, test only). Variants: (a) calibrated with strangers as before; (b) the same with `--stranger-offsets`
(strangers count as one more class when each context's bias is measured); (c) a stored context "none" built from
seven unrelated writers (NLTK Gutenberg corpus: Austen, Chesterton, Edgeworth, Melville, Carroll, Bryant, Burgess,
40,000 words each), so a clear best of "none" means none of these. A first version of (c) built "none" partly
from Book 14 stories and learned the anthology's editor introductions; it was thrown out.

GloVe table, 200-word streams (held-out books: 300 streams):
| variant | held-out books: top right | clear best for an author: called / right | strangers (Book 14, 330): clear best names an author | top score to "none" | Aguilar (200): names an author |
|---|---|---|---|---|---|
| (a) base | 203 (68%) | 23 / 21 | 1 | - | 12 (6%) |
| (b) stranger offsets | 205 (68%) | 23 / 21 | 0 | - | 12 (6%) |
| (c) none context | 191 (64%) | 87 / 57 (66%) | 11 (3%) | 132 (40%) | 15 (8%) |
Neighbour-cluster table: (a) 188 right, no clear best ever called; (c) 173 right, no clear best, top score "none" for
115 of 330 strangers (35%) and 60 of 200 Aguilar.

- A "none" context catches a third to two fifths of strangers by top score, but costs 12-15 points on the authors'
  own streams (it takes some of their streams too), and a clear best of "none" is almost never called (2 of 330): its
  lead is rarely big enough. Calibrating with the none context made the margin optimistic: 38 of 42 right on the
  calibration streams, 57 of 87 on the held-out test.
- Offsets from strangers (b) change little: Defoe's offset goes from -2.9 to -1.5 and the strangers' top scores spread a
  little more evenly (Defoe 140 -> 124 of 330), accuracy unchanged.
- A size correction (score against how much text built each context) was looked at and not built: the offsets do not
  follow web size (pairs: Kipling 11k, Defoe 13k, Dickens 21k; offsets +6.4, -2.9, -3.5), and with three or four
  contexts there is nothing to fit.
- The Book 14 Defoe and Dickens stories swing between 24 and 48 of 60 right with small changes in calibration:
  30 overlapping streams from one story each is too little to rest anything on.
- Reading: a score *lead* between contexts cannot also say "nobody here". The thing to try next is an absolute floor:
  clear best also needs the winning score itself to be higher than strangers' usually get, calibrated the same way.

### An absolute floor for clear best (9 Dec 2026)
Training is on known text only; strangers are used to calibrate and test. `calibrate --floor` (with strangers in the
calibration) searches a minimum winning score together with the margin and keeps it only if it lets more streams be
called at the target; the matcher then needs score >= floor as well as the lead.
- First, how well does anything separate known streams from strangers (GloVe table, 300 held-out-book streams against
  530 strangers; area under the curve, 0.5 = chance)? winning score 0.60, per pair 0.59, lead 0.64, lead per pair
  0.64, share of the stream's pairs that some web knows 0.65, winning score minus the mean 0.55. Nothing is above 0.65.
- The floor search chose no floor in any run (GloVe, GloVe with stranger offsets, neighbour clusters, plain): results
  are identical to the margin alone (GloVe: clear best for 23 held-out streams, 21 right; names an author for 1 of 330
  strangers, 12 of 200 Aguilar). A floor on the winning score adds nothing here because the lead already carries the
  little separation there is.
- Conclusion for 200-word streams on these contexts: "known writer or stranger" is only weakly readable from the web
  scores (about 0.64 area). The margin with strangers in the calibration is the best marker found: it holds claims
  on strangers to 0-6% but calls clear best on under 10% of known streams. Better separation needs more evidence per
  stream (longer streams), richer webs (more than adjacent pairs), or a different kind of signal.

### Skip links and longer streams (9 Dec 2026)
`LEN=200 python3 -m examples.skip_test glove100.gz 1,2,3,4` (host side; three author contexts on GloVe concepts; 300
held-out-book streams; 530 stranger streams: eleven Book 14 writers and Aguilar; offsets and a margin calibrated with
strangers as `calibrate` does). The web links each concept to each of the next `window` concepts (window 1 = adjacent
pairs, what the cells do today).

| stream | window | top right (of 300) | lead separates known from strangers (area) | clear best called / right | strangers claimed (of 530) |
|---|---|---|---|---|---|
| 200 words | 1 | 218 (73%) | 0.61 | 4 / 4 | 6 |
| 200 | 2 | 220 (73%) | 0.62 | 0 | 0 |
| 200 | 3 | 213 (71%) | 0.59 | 0 | 0 |
| 200 | 4 | 210 (70%) | 0.58 | 0 | 0 |
| 600 | 1 | 247 (82%) | 0.70 | 14 / 14 | 3 |
| 600 | 2 | 241 (80%) | 0.67 | 0 | 0 |
| 1500 | 1 | 260 (87%) | 0.78 | 175 / 174 | 86 (16%) |
| 1500 | 2 | 253 (84%) | 0.72 | 17 / 17 | 2 |

- Links that skip words do not help: window 2 matches window 1 and wider windows are slightly worse; the webs grow
  (14,500 to 30,000 pairs per context) and the evidence per stream does not improve.
- Length does: 73% -> 82% -> 87% top right as the stream goes 200 -> 600 -> 1500 words, and the lead separates known
  from strangers better (0.61 -> 0.70 -> 0.78). At 1500 words clear best is called for 175 of 300 known streams, 174 right,
  while claiming 16% of strangers. (The margin is calibrated at a 90% target over a calibration mix of about as many
  strangers as known streams; the test has more strangers than known, so the overall precision in the test is lower.
  The calibration mix should look like the real mix.)
- So for a batch job the useful lever is how much text goes into one stream (and a calibration at that length), not
  a richer link between neighbours.

### Stream-length sweep through the real CLI, and a correction (10 Dec 2026)
`LEN=400 TABLEOPTS="--vectors glove100.gz" bash examples/none_of_these.sh` (calibration with strangers at each length: 165
stranger streams, 180 known; test: 300 held-out-book streams, 330 Book 14 strangers, 200 Aguilar). Lengths are capped
at 1500 because the shortest Book 14 story has only about 1,700 words in its test half.

GloVe table:
| stream length | top right (of 300) | clear best called / right on held-out books | strangers claimed: Book 14 (of 330) | Aguilar (of 200) |
|---|---|---|---|---|
| 200 words | 203 (68%) | 23 / 21 | 1 (0%) | 12 (6%) |
| 400 | 216 (72%) | 60 / 53 (88%) | 9 (3%) | 23 (12%) |
| 800 | 214 (71%) | 65 / 54 (83%) | 11 (3%) | 14 (7%) |
| 1500 | 219 (73%) | 93 / 78 (84%) | 19 (6%) | 16 (8%) |
Neighbour-cluster table: top right 188 / 210 / 209 / 209 at 200 / 400 / 800 / 1500. Its margin is badly overfitted at
longer lengths: at 800 it was set from 5 calls (100% right) and on the test 26 were called, 6 right; at 1500, 12
calibration calls then 31 test calls, 15 right; at 400 no lead reached the target.

- Correction to the host-side result above (73% -> 82% -> 87% over 200 -> 600 -> 1500): the real pipeline gains much less
  (68% -> 73%). The pipeline is right (the pairs a stream produces equal those expected from its tokens, and the stored web
  equals a web built on the host); the difference is one author. The held-out book streams overlap heavily (100 streams of 1500
  words from half a book), so each author is nearly all-or-nothing: at 1500 words per author right of 100, host test
  Kipling 98, Dickens 62, Defoe 100; CLI Kipling 100, Dickens 52, Defoe 67. Defoe's single held-out book (Sheppard, 8,000 words
  in the test half) flips with the offset, and moves the total by a third. So the length gain is real for Kipling and
  small elsewhere; read per-author figures, not totals.
- Dickens stays near 50-60% at every length: the held-out book (A Tale of Two Cities) differs from the four Dickens books
  the context is built from, and a stream cannot make up for that. Where a held-out book differs from the training books
  the limit is the contexts (what they were built from), not evidence per stream.
- The marker for strangers gets worse as streams get longer, because the margin that gives 90% on the calibration mix
  is lower relative to scores: strangers claimed rises 0% -> 3% -> 3% -> 6% (Book 14) at about the same share of known
  streams called. Precision on the test mix (known + strangers together) is lower than the 90% aimed for.
- Next: more, and more varied, training books per author (a context built from the author's range, not four books), and
  more held-out books per author, so that a test result is not one book per author.

### Leave one book out, 21 books (10 Dec 2026)
`python3 -m examples.lobo_test [glove100.gz]` (host side). Kipling 7 books (Jungle Book, Just So, Puck, Kim, The Day's Work,
From Sea to Sea, Verses), Dickens 8 (Copperfield, Great Expectations, Christmas Carol, Drood, Two Cities, Nickleby, American
Notes, Reprinted Pieces), Defoe 6 (Crusoe, Moll Flanders, History of the Devil, Sheppard, Atalantis Major, Dickory Cronke);
2.4 million words, licence text stripped. For each book in turn the author's context is built from the author's other
books; 60 random streams of the held-out book are matched against the three authors. Offsets are cross-fitted (those for a
held-out book come from the other books' streams). Share right, with offsets, mean over each author's books:

| table | stream | Kipling | Dickens | Defoe | all 21 books |
|---|---|---|---|---|---|
| GloVe | 200 words | 88% | 59% | 93% | 78% |
| GloVe | 600 | 95% | 62% | 96% | 82% |
| GloVe | 1500 | 96% | 68% | 98% | 86% |
| neighbours | 200 | 90% | 60% | 91% | 79% |
| neighbours | 600 | 97% | 65% | 94% | 84% |
| neighbours | 1500 | 98% | 68% | 98% | 86% |

By kind of book (GloVe, 1500 words): novels 94%, stories 92%, poetry 100% (Kipling's Verses), essays 70%, travel 49%.
- Over many books the picture is clearer than with one test book each: Kipling and Defoe are recognised at 95-98% from 600
  words, whatever kind of book is held out (even Kipling's travel letters and Defoe's History of the Devil).
- Dickens is the weak author, and the failures are specific: Christmas Carol (36/60 at 1500), American Notes (7/60 or 0/60)
  and Reprinted Pieces (8/60 or 7/60) against 54-60/60 for his novels. His context is built almost wholly from novels, so
  non-fiction and short pieces look like someone else's. Where each of those streams goes was not looked at.
- The two tables are level here (86% each at 1500): the vector table gives no gain over neighbour clusters on this
  author task (as before), and both are far above a bare majority guess (33%).
- Offsets matter a lot for Dickens: raw top scores get his novels 17-58 of 60 and American Notes 0-3, with offsets 33-60.
- The single-book results earlier in this file (Two Cities 52/100, Sheppard flipping) were low because of the book, not the
  method: averaged over the author's books and with cross-fitted offsets the same method reaches 86% at 1500 words.
- Next: a clear best calibrated in this leave-one-book-out setting (and with strangers), and Dickens contexts that include
  non-fiction (more of his essays/travel, if you have them).

### Clear best calibrated honestly: leave one book out, with strangers (10 Dec 2026)
`python3 -m examples.lobo_calibrate [glove100.gz]` (host side). 21 books; for each held-out book the offsets and the 90%-target
margin are learned from the OTHER 20 books' streams (each scored by its own leave-one-out contexts) and, in one variant, from
calibration strangers; tested on the held-out book (60 streams) and on separate test strangers (10 sources: five Book 14
writers, Aguilar vol 1 or 2, four NLTK writers; 30 streams each; other 10 sources calibrate; 6,300 test stranger streams).
Totals over the 21 folds (1,260 known test streams):

| table | stream | top right | calibrated on known only: called / right / strangers claimed | calibrated with strangers: called / right / strangers claimed |
|---|---|---|---|---|
| GloVe | 200 words | 78% | 65% / 89% / 38% | 41% / 95% / 13.8% |
| GloVe | 600 | 82% | 82% / 88% / 58% | 54% / 95% / 17.8% |
| GloVe | 1500 | 86% | 90% / 89% / 74% | 66% / 95% / 23.2% |
| neighbours | 200 | 79% | 66% / 87% / 41% | 40% / 96% / 14.8% |
| neighbours | 600 | 84% | 86% / 89% / 59% | 60% / 95% / 17.7% |
| neighbours | 1500 | 86% | 94% / 88% / 75% | 72% / 95% / 19.3% |
("called" = share of known test streams given a clear best; "right" = share of those right.)
- Margin from known streams alone calls most known streams at about 89% right, but also claims 38-75% of strangers:
  without strangers in the calibration clear best means nothing about "known writer".
- With strangers in the calibration the target holds: 95% right on the known streams it calls (above the 90% aimed for, on
  held-out books this time), while strangers claimed fall to 14-23%. The price is that fewer known streams get a clear best
  (41% -> 66% as streams go from 200 to 1500 words, neighbours 40% -> 72%).
- Per author (GloVe, 1500 words, with strangers): Kipling called 74% / 100% right; Defoe 80% / 100%; Dickens 50% / 85%.
- The chance a stranger is claimed rises with stream length (13.8% -> 23.2%) as well as the known calls; the two trade off.
- "Right out of everything called" (35-41%) depends on the mix: here 5 stranger streams for each known one; with the
  calibration mix (about 1 stranger to 4 known) precision is higher. Calibrate with the mix you expect.

### Does the kind of training text matter? Fiction against non-fiction (10 Dec 2026)
`python3 -m examples.genre_swap [glove100.gz]` (host side). Non-fiction (6 books): From Sea to Sea, American Notes,
Reprinted Pieces, History of the Devil, Atalantis Major, Sheppard. Fiction (14): the other novels and story books (Kipling's
Verses left out). Each author's training text is capped at 160,000 words in every regime, so only the kind of text differs.
Share of streams right (with offsets cross-fitted from the other test books), mean over test books:

| trained on -> tested on | table | 600 words | 1500 words |
|---|---|---|---|
| fiction -> fiction (each book left out) | GloVe | 83% | 89% |
| fiction -> fiction | neighbours | 84% | 89% |
| non-fiction -> fiction | GloVe | 66% | 78% |
| non-fiction -> fiction | neighbours | 74% | 81% |
| fiction -> non-fiction | GloVe | 67% | 77% |
| fiction -> non-fiction | neighbours | 74% | 83% |
| non-fiction -> non-fiction (each book left out) | GloVe / neighbours | 46% / 46% | 44% / 41% |

- Matching the kind of text matters more than any table choice: fiction trained and tested on fiction 89% at 1500 words, against
  77-83% when train and test kinds differ, either way round, at equal training size. The same held for authors: Dickens drops
  from 77-78% (fiction -> fiction) to 55-68% when tested on his non-fiction.
- Fiction -> non-fiction by book (GloVe, 1500): From Sea to Sea 100%, History of the Devil 97%, Atalantis Major 98%, Reprinted
  Pieces 73%, American Notes 48%, Sheppard 47%. Kipling's and Defoe's non-fiction is recognised from fiction; Dickens's
  travel and Sheppard (a 1724 pamphlet) are not.
- Non-fiction -> non-fiction is not a fair comparison: with one book left out an author has very little non-fiction left (Defoe
  33,000 words with History of the Devil out; Kipling has no other non-fiction at all, so is not tested), and the figures
  (41-46%) mostly reflect contexts too small to separate the authors. A fair test of non-fiction training needs more
  non-fiction books per author.
- So yes: what the contexts are built from drives the result at least as much as the matching method. More non-fiction by
  each author (letters, essays, travel, speeches) would both test this properly and fix Dickens's weak spot.

### Twelve more books: Kipling and Dickens non-fiction, and a rerun of everything (10 Dec 2026)
*(Numbers in this section were made before the apostrophe fix described in the next section. The leave-one-out figures move by one to three points; the genre-swap, stranger and calibration figures move more. Use the corrected ones below.)*
Books 26-44 came in on 10 Dec. Duplicates (Book 26 = Book 17 Dickens American Notes; Book 25 sent twice; Book 33 = Book 23
From Sea to Sea; Book 37 = Kim in another edition) were dropped. Added to the tests (32 books now tested, 35 loaded):
Kipling: Captains Courageous, Life's Handicap, The Kipling Reader (selections), Letters of Travel (1892-1913), Letters of Marque,
American Notes (Kipling's), The Irish Guards in the Great War vol. 1; Dickens: Pictures from Italy, The Uncommercial Traveller,
The Battle of Life, The Perils of Certain English Prisoners. Training only (under 20,000 words): Independence (Kipling),
A Message from the Sea, Going into Society (Dickens). New strangers: Book 42 (a multi-writer anthology, calibrates) and Book 35,
J. L. Kipling's Beast and Man in India (his father; tests). Books that share passages with another (found by matching 8-word
runs: Letters of Marque 34% and Kipling's American Notes 20% inside From Sea to Sea; Kipling Reader 9% / 5% inside Jungle Book /
Day's Work) are left out of each other's training. The Christmas stories Perils, Message and Going into Society are partly by
other writers (Wilkie Collins and others) in the original magazine numbers.

**Leave one book out (`examples.lobo_test`, 60 streams per book, share right with cross-fitted offsets).**

| table | 200 words | 600 words | 1500 words |
|---|---|---|---|
| GloVe vectors | 77% | 85% | 87% |
| neighbour clusters | 76% | 83% | 85% |

(21 books before: 78/79%, 82/84%, 86%.) At 1500 words, by author (GloVe): Kipling 98%, Defoe 97%, Dickens 69%. By kind of
book: history 100%, poetry 100%, novels 95%, stories 92%, travel 72%, essays 73%.
- Kipling's new non-fiction is recognised: Letters of Travel 93%, Letters of Marque 100%, American Notes 92%, Irish Guards 100%.
- Dickens is still the weak author, and more non-fiction did not fix it in this test because his context is mostly novels. Where the
  misses went (GloVe, 1500 words, of 60): Pictures from Italy -> Kipling 44; American Notes -> Defoe 34; Reprinted Pieces ->
  Defoe 25, Kipling 13; Uncommercial Traveller -> Defoe 19; Perils of Certain English Prisoners -> Defoe 35 (short, partly
  co-written). His travel goes to Kipling (also a travel writer), his essays and prisoners story to Defoe.

**Fiction against non-fiction again (`examples.genre_swap`, now 13 non-fiction and 21 fiction books).** This corrects the
earlier reading. Share of streams right at 1500 words, GloVe / neighbours:

| trained on -> tested on | 160,000-word cap | 25,000-word cap (every regime the same size) |
|---|---|---|
| fiction -> fiction (each book left out) | 89% / 87% | 82% / 85% |
| non-fiction -> fiction | 78% / 84% | 72% / 77% |
| fiction -> non-fiction | 84% / 84% | 74% / 80% |
| non-fiction -> non-fiction (each book left out) | 65% / 69% | 74% / 73% |

- At the large cap, non-fiction trained on non-fiction (65-69%) did worse than fiction trained on non-fiction (84%). Part of that is
  size: with History of the Devil out, Defoe has only 27,000 words of non-fiction left (3% on that book). The 25,000 cap removes it.
- At equal size the two are level (74% and 73-80%), so training on the matching kind of text is not a general gain. It depends on the
  author: Dickens gains a lot (fiction-trained 50% on his non-fiction, non-fiction-trained 78%; Pictures from Italy 20% -> 100% with
  GloVe), Defoe about the same (82% / 86%), Kipling loses (87% / 63%): From Sea to Sea falls from 97% to 38% once its two
  relatives are left out of training and only the war history and the later letters remain. His fiction (India, Kim) matches his travel
  writing better than his other non-fiction does.
- So the earlier line "matching the kind of text matters more than the table" overstated it. What the contexts pick up is a mixture of
  voice, subject and period, and which of those the training text covers matters more than its label as fiction or non-fiction.

**Clear best, calibrated honestly (`examples.lobo_calibrate`, 1,920 known and 10,560 stranger streams, GloVe).**

| length | calibrated on known only: called / right / strangers claimed | with strangers: called / right / strangers claimed |
|---|---|---|
| 200 | 55% / 89% / 38% | 32% / 94% / 15% |
| 600 | 86% / 89% / 67% | 52% / 96% / 23% |
| 1500 | 95% / 89% / 82% | 75% / 96% / 38% |

(Neighbours, with strangers: 37/61/73% called, 94/96/96% right, 15/26/30% claimed.) Called streams stay about 95% right and the
target holds on held-out books. Strangers claimed went up from 23% (21 books) to 38% at 1500 words, and the breakdown shows
why: by source at 1500 words, Poe 94% (all claimed as Defoe), James 63% (Defoe), **J. L. Kipling 62% (all as Kipling)**, Austen 51%
(Defoe), Stockton 39% (Kipling), Aguilar 29%, Alice 25%, Edgeworth 25%, Irving 15%, Busterbrown 7%, Harte 3%.
- Rudyard Kipling's father is read as Kipling in 62% of 1500-word streams (9% at 200 words, 39% at 600). Same name, same India, same
  period, so the engine cannot yet tell father from son; whether that is style or subject is not separated here.
- Formal nineteenth-century prose by others (Poe, James, Austen) is claimed as Defoe. The context holds a wide, old-fashioned register
  as well as one man's habits.
- The calibration got looser as the known set grew and more of it was easy (Kipling, Defoe); the stranger share in calibration is now
  small next to the known share. Weighting the calibration strangers up is the obvious next step; not tried.

### Apostrophes, weighted calibration, period, and contemporaries (10 Dec 2026, evening)
**A tokeniser fault, fixed.** `vm.ingest.words` kept "don't" as one word with a straight apostrophe but split "don’t" into "don" and
"t" with a curly one. 17 of the 35 books use straight apostrophes, the rest curly (all NLTK texts, Book 14, Aguilar and J. L. Kipling
straight; the wonders anthology curly), so the known contexts mixed both and a text's apostrophe style leaked into the scores. `words`
now treats typographic apostrophes as plain ones (tests added; 157 pass). Everything below was rerun on the corrected tokens
(`examples/score_dump.py` scores every stream against every leave-one-book-out fold once; `examples/calib_analysis.py` and
`examples/same_era.py` work from that).

**Leave one book out, corrected (32 books).** GloVe 78% / 85% / 89% at 200 / 600 / 1500 words (before 77 / 85 / 87), neighbours
78 / 83 / 86 (before 76 / 83 / 85). By author at 1500, GloVe: Kipling 98%, Defoe 96%, Dickens 74% (was 69%). By kind: history 100%,
poetry 100%, novels 96%, stories 92%, travel 77%, essays 74%. So the headline accuracy was not an artefact; the stranger and era
analyses were more affected. Misses at 1500 (of 60): Pictures from Italy -> Kipling 37; American Notes -> Defoe 20; Reprinted Pieces
-> Defoe 24, Kipling 13; Uncommercial Traveller -> Defoe 18; Perils -> Defoe 24, Kipling 11.

**Fiction against non-fiction, corrected (1500 words, with offsets, GloVe / neighbours).**

| trained on -> tested on | 160,000-word cap | 25,000-word cap |
|---|---|---|
| fiction -> fiction (each book left out) | 89% / 91% | 83% / 85% |
| non-fiction -> fiction | 82% / 82% | 76% / 75% |
| fiction -> non-fiction | 82% / 81% | 76% / 75% |
| non-fiction -> non-fiction (each book left out) | 69% / 66% | 67% / 75% |

This withdraws two earlier statements. The large Dickens gain from matched non-fiction training (50% -> 78%) mostly came from the
apostrophe fault: corrected, Dickens is 63% fiction-trained and 64% non-fiction-trained at the small cap. And at equal size
non-fiction training is no better than fiction training on non-fiction (67-75% against 75-76%), and worse at the large cap. Kipling's
fiction still describes his non-fiction better than his other non-fiction does (87% against 63% at 25,000 words, GloVe). Training on
the matching kind of text is not a general gain; same-kind fiction -> fiction is simply the easiest case.

**Weighted calibration (`calib_analysis`, 1500-word streams).** Each calibration stranger row counts x times when the clear-best margin
is chosen (90% of calls right, strangers counted wrong). Test: held-out book's streams and the other half of the stranger sources.

| weight | GloVe: known called / right / strangers claimed | neighbours: known called / right / strangers claimed |
|---|---|---|
| known only | 99% / 89% / 89% | 93% / 89% / 71% |
| x1 (as before) | 77% / 96% / 35% | 78% / 96% / 30% |
| x3 | 61% / 99% / 18% | 66% / 98% / 9% |
| x6 | 53% / 100% / 12% | 56% / 99% / 4% |
| x12 | 43% / 100% / 7% | 48% / 99% / 3% |
| x24 | 36% / 100% / 4.5% | 42% / 100% / 1.7% |

Share of calls right if known and stranger streams arrived 1:1 (1:5): GloVe 47% (16%) known only, 66% (29%) x1, 77% (40%) x3,
82% (48%) x6, 89% (62%) x24; neighbours 50% (18%), 69% (33%), 86% (58%), 92% (72%), 96% (83%). Weighting works and gives a dial: x3 to
x6 keeps about half the known streams with a clear best at 99-100% right and cuts strangers claimed to 4-12%. The neighbour table
does better here than GloVe (it separates strangers more cleanly). At 600 words (GloVe) x3 calls 32% of known streams, 99% right,
6% of strangers; at 200 words little is left to call (13% at x3). J. L. Kipling is still claimed as Kipling 38% (GloVe) / 14%
(neighbours) at x3 and Poe as Defoe 45% / 18%.

**Period (`calib_analysis`, 32 dated stranger sources, 1599-1915).** Defoe about 1722, Dickens about 1850, Kipling about 1900, so with
these three alone author and period are the same variable. Strangers follow the period: at 1500 words, 47% of stranger streams go to
the author nearest in time (31% when the years are shuffled; p < 0.001; GloVe), rank correlation of source year with the author's
period +0.42 (neighbours +0.40, 49% against 32%). Contemporaries of Kipling (13 sources) go to Kipling 43% against 20% for the rest
(neighbours 50% / 19%); contemporaries of Dickens (15) go to Dickens 39% against 22% (37% / 27%). Examples (GloVe, 1500 words):
Hawthorne 98% Dickens, Carroll 92%, Aguilar 72-81%, Brown 74%; J. L. Kipling 89% Kipling, Hardy 73%, Bryant 68%, Chesterton 60%,
Stockton 61%; Shakespeare 64-96% Defoe, the King James Bible 71%. Not everything follows the calendar: Poe 84%, Austen 72-88%, Hogg
74%, Twain 78% and James 61% go to Defoe, and verse goes to Kipling (Blake 99%, Milton 80%) because his poetry is the only verse in
the training, so genre as well as period is carried. Within an author, accuracy does not follow the year of the book (rank
correlations near zero for Dickens and Kipling; Defoe's six books -0.57, too few to read).

**Contemporaries as known authors (`same_era`, 38 books, five contexts: Kipling, Dickens, Defoe, Austen 1811-17, Chesterton 1908-11).**
At 1500 words, share right with five authors (three authors, same books): Austen 100%, Chesterton 97% (99% neighbours), Defoe 86%
(90), Kipling 81% (97), Dickens 27% (66). Chesterton is as close in time to Kipling as anything here and is still told apart, but
18% of Kipling streams now go to Chesterton, and Dickens, the author with the broadest context, loses the most (his streams spread:
Chesterton 21%, Austen 19%, Defoe 19%, Kipling 15%). Format control: Austen and Chesterton come from NLTK copies, so if the file
preparation drove their 100% then other NLTK texts would go to them more than texts from the Gutenberg uploads do; the opposite
happens (31% of NLTK strangers go to Austen or Chesterton, 74% of the others). So a period is not the whole of what is recognised:
two writers of the same years are separated cleanly, though the engine confuses neighbours in time more than distant ones.

**Reading this.** Period and genre are real components of what the contexts hold, alongside the individual's habits. That is
consistent with the engine doing what it was built for (what tends to follow what in a body of text), and it means the author
results should be read as "this author's voice, in their period and genre" rather than the person alone. Cleaner separation of the
person would need several known authors per period and genre, as Austen and Chesterton begin to give.

### How much text per author, and how wide the table should be (10 Dec 2026, evening)
Scripts: `examples/scale_tests.py` (`curve`, `width`, `clean`), `examples/score_dump.py` (now takes `TABLE=own:clusters:vocab` and
`SMOOTHV=`), `concepts_from(..., limit=)` (default 255; the width test uses 65535). Same 32 books, three authors, same streams,
cross-fitted offsets as the leave-one-book-out test; GloVe table; share right averaged over books.

**Learning curve (every author's context capped at the same number of words, random 2,000-word pieces, two draws averaged).**

| words per author | 600-word streams | 1500-word streams | Dickens at 1500 |
|---|---|---|---|
| 10,000 | 63.9% | 69.1% | 50% |
| 25,000 | 69.3% | 77.1% | 60% |
| 50,000 | 75.9% | 82.2% | 65% |
| 100,000 | 78.7% | 86.2% | 69% |
| 200,000 | 79.6% | 87.0% | 70% |
| 400,000 | 81.1% | 87.0% | 70% |
| all (Kipling 1.08M, Dickens 1.58M, Defoe 0.42M) | 84.1% | 88.1% | 72% |

Accuracy at 1500 words climbs steeply to about 100,000 words per author (+17 points from 10,000) and is nearly flat after 200,000
(+1 more at the full text). At 600 words it keeps rising slowly. Dickens, the varied author, is the one still gaining. More text of
the same kind has diminishing returns in this table; breadth (more genres, more authors) is where the unexplored gain is.

**Table width, 8 bits to 16 bits (`width`, `clean`).** Concepts = own commonest words + k-means clusters of the rest of the vocabulary
(GloVe) + the catch-all. The first run built the table from all the text, including the held-out book; `clean` repeats it with
the table built from one half of the books and the other half tested (the table never sees the tested book; a word it has not
seen goes to the catch-all), then swapped. The clean results are the ones to use; the leak turned out to be small.

| concepts (bits) | share right, 1500 words, clean, smoothing as at 200 | 600 words | pairs held per context | share of grid used | stream pairs the right web has seen |
|---|---|---|---|---|---|
| 199 (8) | 88.8% | 84.5% | 22,900 | 58% | 97% |
| 1,201 (11) | 96.0% | 92.2% | 73,200 | 5.1% | 83% |
| 5,001 own words (13) | 98.9% | 96.0% | 82,000 | 0.33% | 72% |
| 6,501 (13) | 98.3% | 94.9% | 94,600 | 0.22% | 70% |
| 11,001 (14) | 98.6% | 96.6% | 98,800 | 0.08% | 66% |
| 20,001 own words (15) | 99.0% | 97.0% | 100,200 | 0.025% | 63% |
| about 38,000, every word its own concept (16) | 99.2% | 97.5% | 100,800 | 0.007% | 60% |

(Pairs held, grid share and coverage are from the first run; the clean run agrees within a few points.) By author at 1,500 words with
the widest tables: Kipling 100%, Defoe 99-100%, Dickens 97-98% (8 bits: 99, 95, 73).
- A wider table does give much finer recognition: 88.8% to 98-99% on the same books, and Dickens, the weakest author, goes from 73%
  to 97-98%. Most of that arrives by 1,200 to 6,500 concepts; going on to 16 bits adds about a point.
- Sparsity is real and measured: the share of the n x n grid in use falls from 58% to 0.007%, and 62-69% of the distinct pairs in the
  text are seen only once. Coverage (the share of a stream's pairs its true author's web has seen) falls from 97% to 57-60%. It did
  not detract from recognition, because a pair that is seen is strong evidence and a pair that is not is simply uninformative. The
  number of pairs a context actually holds levels off at about 100,000 whatever the width, because it is limited by the amount of text
  (about 1 million words per author), not by the table. Keeping the pairs seen once (min_count 1) adds 0 to 1 point and costs three times the pairs.
- A condition: the score's smoothing term (`SMOOTH * vocab * vocab` in `vm/scoring.py`) grows with the number of concepts. Left to
  grow, a wider table gives only 88% to 91-94% (the unseen-pair floor swamps the web's total). Fixed at what a 200-concept table
  would use, it gives the numbers above. The code still passes the table size, so a wide table needs that changed (or `vocab`
  given as a constant). Offsets hide part of this effect, which is why the raw (uncalibrated) scores of the first run look so poor.

**Strangers with a wider table (13-bit table, 6,501 concepts, 1,500-word streams, weighted calibration).** Closed-set recognition is
near perfect, but strangers are only somewhat better rejected: x6 weight calls 58% of known streams at 100% right and claims 8.8% of
strangers (8 bits: 53% / 100% / 11.5%); x12 38% / 100% / 2.4% (8 bits 43% / 100% / 7.3%). Poe is no longer claimed (0% at x3; was
45%), but J. L. Kipling is claimed more at x6 (38% against 28%). At 600 words x6 calls 21% and claims 1.2% of strangers. The era effect is
still there (nearest-in-time 57% against 41% shuffled). So width buys finer discrimination among the known authors; it does not by
itself solve "none of these".

**Memory, an estimate not a measurement.** At about 100,000 pairs per context, a sparse store needs each pair's two concept numbers
and a 3-bit strength: 100,000 x (2 x 13 + 3) is 2.9 Mbit per context at 13 bits, 3.5 Mbit at 16 bits. A dense table is out of the
question beyond about 11 bits (65,535 x 65,535 pairs x 3 bits is 1.6 GB). Three authors at 16 bits is about 10 Mbit, which is in the range of a
Kintex-7 325T's block RAM (16 Mbit) but not of the Tang Nano.

### Ten authors (10 Dec 2026, night)
Alan's Books 45-68 added Twain (6 books), Stevenson (4), Swift (2: Gulliver, the Drapier's Letters), Fielding (2: a satire and a volume
of plays and journalism), Conan Doyle (5) and three more Austen (with the three NLTK ones, six). Chesterton (three NLTK books) is the
tenth author. Left out: Book 50 (a 3,500-word list of timestamps) and Book 64 (98% of it is inside Book 61). Script:
`examples/many_authors.py` (books read from `NEWBOOKS`, default `/tmp/b45`; the texts are not in the repo). Leave one book out as
before, 56 tested books, 60 streams each, offsets cross-fitted, ten contexts per fold. Words per author: Kipling 1.13M, Dickens 1.62M,
Austen 0.73M, Twain 0.61M, Doyle 0.56M, Defoe 0.43M, Chesterton 0.21M, Stevenson 0.21M, Swift 0.19M, Fielding 0.11M.

| table | 600 words | 1500 words | the 32 original books alone, 1500 words (three authors: 88.8% at 8 bits, 98.6% at 13) |
|---|---|---|---|
| 8 bits (199 concepts) | 44.5% | 47.9% | 41.9% |
| 13 bits (6,501 concepts, smoothing fixed as at 200) | 79.2% | 84.1% | 82.9% |
| 13 bits, every author capped at 100,000 words | 63.7% | 72.3% | 70.3% |

- Ten authors on an 8-bit table does not work: with 199 concepts the small-context authors (Swift, Fielding) pull streams from
  the others and Stevenson, Defoe and Fielding fall to 4%, 29% and 0%. The table width that was a refinement with three authors is the
  thing that makes ten possible.
- At 13 bits, 1500 words, by author: Austen 100%, Chesterton 100%, Kipling 92%, Twain 92%, Defoe 87%, Doyle 80%, Swift 75%, Dickens 70%,
  Fielding 66%, Stevenson 65%. The ten-way contest costs the original three authors about 15 points (98.6% -> 82.9%); Dickens suffers
  most (97% -> 70%). By kind: plays 98%, speeches 100%, poetry 97%, stories 91%, novels 87%, essays 82%, travel 76%, history 18%.
- Equal size is not the same as fair: capping every author at 100,000 words costs 12 points (84% -> 72%), so with ten authors the
  amount of text per author matters again. The three smallest authors (Fielding 112k, Swift 193k, Stevenson 207k) are the weakest
  or near it.
- Where the wrong streams go, and what that says. The misses are largely about subject and period, not the person: the two
  military histories go to each other's author (Kipling's *Irish Guards* 5% right, 92% to Doyle; Doyle's *Great Boer War* 30%, 53% to
  Kipling); *Treasure Island* goes to Kipling (42%, adventure), *Jekyll and Hyde* to Doyle (30%, Victorian crime and gothic), *Gulliver* to
  Defoe (50%, same years and same travel satire), Fielding's satire to Swift (40%), and Dickens's *Pictures from Italy* to Kipling (47%,
  travel). The engine learns "this kind of writing in this kind of period" and the author with the most similar writing wins.
- Austen and Chesterton, the two with their own period and manner, are separated perfectly at 1500 words.

**Four more books (Books 69, 70, 71, 74: Swift's *Tale of a Tub*, Fielding's *Joseph Andrews* vol. 1, Twain's *A Tramp Abroad*,
Stevenson's *In the South Seas*; 72 and 73 were copies of 51 and 55) — rerun, 13 bits, 60 tested books.** 600 words 80.6%, 1500 words
85.5% (was 79.2% and 84.1%). By author at 1500 words: Austen 100, Chesterton 100, Twain 95 (was 92), Kipling 92, Swift 88 (75), Doyle 82,
Defoe 81 (87), Fielding 78 (66), Dickens 74 (70), Stevenson 61 (65). Travel 82% (76), novels 88%, essays 82%, history 18%. The authors
that gained are the ones that gained most text (Swift +46,000 words, Fielding +65,000, Twain +160,000); Stevenson, who gained a travel
book of 105,000 words, did not (61%): *Treasure Island* still goes to Kipling (55%) and *Jekyll and Hyde* to Doyle (30%) and Chesterton
(22%). Military history is still the clearest subject effect: *Irish Guards* 2% right, 97% to Doyle; *Great Boer War* 33%, 58% to Kipling.

**Four more books (Books 75, 76, 77, 79: Stevenson's *Kidnapped*, *Catriona* and *Travels with a Donkey*, Doyle's *Memories and
Adventures*; 78 was a copy of 63 and 80 of Kipling's *Irish Guards*) — rerun, 13 bits, 64 tested books.** 600 words 81.4%, 1500 words
87.3% (was 80.6% and 85.5%). By author at 1500 words: Austen 100, Chesterton 98, Twain 94, Kipling 93, Doyle 93 (was 82), Swift 86,
Fielding 82, Defoe 82, Dickens 75, Stevenson 75 (was 61). Stevenson, who gained 220,000 words and two adventure novels, now stands at
75%; *Treasure Island* and *Jekyll and Hyde* are no longer among the misses. Kinds: memoir 97%, stories 95%, novels 91%, travel 85%,
essays 73%, history 49% (was 18%). The one history still wrong is *Irish Guards*: 5% right, 93% to Doyle. Weakest books now: Stevenson's
*Virginibus Puerisque* 13% (37% to Swift: essays by an essayist read as the older essayist), Kipling's *Irish Guards*, Dickens's *Pictures
from Italy* 43% and *American Notes* 47%, Defoe-like *Gulliver* 58% (42% to Defoe). Adding an author's own other books of the same sort
(novels, adventure) is what moved Stevenson and Doyle, in line with the learning curve: amount and breadth of text per author, not table
size, is now the lever.

**Books 83-85 (Dickens's *A Child's History of England*; two short Defoe pamphlets, *An Humble Proposal* 14,000 words and *A Seasonable
Warning* 6,000; Books 81 and 82 were copies of *American Notes* and *Reprinted Pieces*), 13 bits.** Three runs at 1500 words:
all three added and the history tested 84.8%; the history used for training only 86.4%; before any of the three 87.3%.
- The Defoe pamphlets (20,000 words, 4.5% more text) are worth little but cost nothing: Defoe 82% -> 84%, which is within the noise
  of three books. They are too short to be tested (training only). More Defoe of book length is what Defoe needs.
- *A Child's History of England* is read as Swift (53%), Kipling (18%) and Defoe (13%): 5% right as a test book. Dickens has no other history,
  so the subject and the old-fashioned narrative of kings and wars point elsewhere. Worse, putting it into Dickens's training pulls the
  other eleven Dickens books from 75% to 68% (Dickens context 1.62M -> 1.78M words), and *Drood* and *Nickleby* now drift to Austen
  (23%, 28%). So here more text from the right author made that author harder to recognise, which the learning curve did not show
  for typical text. Likely candidate (not tested): the web keeps a count only as a 3-bit log strength (1 to 7, saturating at 64 sightings),
  and Dickens's context is the largest, so adding a different kind of text moves the common pairs it saturates on without sharpening
  the rare ones. A finer strength, or a cap on the words per context, is the thing to try.

**Library notes (10 Dec 2026, 22:20).** Removed from the ten-author library at Alan's request, kept in `examples/many_authors.py` under
`REMOVED` so they can be put back: *A Child's History of England* (Book 83; recognised 5% of the time and cost the other Dickens books
7 points), *An Humble Proposal* (Book 84) and *A Seasonable Warning* (Book 85) (together 20,000 words of Defoe; +2 points, within noise).
Not used because they are copies: Books 50 (a list of timestamps), 64, 72, 73, 78, 80, 81, 82 (see above). Library now: 64 tested books,
ten authors, 7.5 million words (reference run: 87.3% at 1500 words, 81.4% at 600).

**Equal-size contexts (13 bits, each author capped at the same number of words, random 2,000-word pieces, two draws).**

| words per author | 600 words | 1500 words | Kipling | Dickens | Defoe | Twain | Stevenson | Swift | Fielding | Doyle | Austen | Chesterton |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 100,000 | 64.5% | 73.8% | 88 | 54 | 56 | 82 | 59 | 77 | 44 | 71 | 100 | 98 |
| 150,000 | 68.7% | 77.8% | 90 | 56 | 60 | 86 | 64 | 84 | 78 | 71 | 100 | 98 |
| all usable text | 81.4% | 87.3% | 93 | 75 | 82 | 94 | 75 | 86 | 82 | 93 | 100 | 98 |

(at 1500 words; Fielding cannot reach 150,000 when his longer books are held out, so his figure is partly uncapped.) Making the contexts
even does not help; it removes accuracy where the big contexts had more to offer (Dickens -19, Doyle -22, Defoe -22 at 150,000). So the idea that
Dickens's large context loses precision because the 3-bit strength saturates is not supported by this test: cutting his text to a
tenth hurts much more than the 164,000-word history did. The saturation question needs its own test (finer strengths), and the
Child's History problem is better read as a register mismatch, not a size one.

## Other kinds of data (10 Dec 2026, night)

Same engine, same pair web and score, three data sets that are not text. Scripts: examples/malware_family.py,
examples/keystroke_user.py, examples/activity_wisdm.py; raw outputs in docs/other_data/.

**Malware family from Windows API calls** (Mal-API-2019, cleaned copy: 6,361 samples, 8 families, 314 calls, repeats collapsed;
the supplied train/test split, 1,273 held out). Per-pair score, offsets cross-fitted in the training set.
All training (families 205-758 samples): 28% right, Adware swallows the rest (smallest web, highest score per pair).
Equal training (200 per family): 31 / 36 / 36 / 40% for streams of 30 / 100 / 300 calls / whole sample (chance 12.5%).
100 per family: 29 / 33 / 38 / 41%. Adware 70-90% right, Virus ~55%, Downloader 40-60%, Trojan 10-30%. Weak compared with
the authors (88%): family labels are loose (many families share the same calls), so a ceiling may be set by the labels.

**Who typed it** (KeyRecs fixed-text, 99 people, one password retyped ~100 times per session). Each retype = hold and
down-to-down times, 8 equal-use bands each, symbol = (measurement, band). Web from session 1, test on session 2.
Neighbour pairs: 1 retype 45%, 3 retypes 63%, 5 retypes 68%, 10 retypes 73% (chance 1%). Same symbols without order: 45/61/66/69%.
Order adds only a few points here: the password is short and fixed, so most of the signal is in the individual timings.

**Which activity** (WISDM phone accelerometer, 51 people, 18 activities, 20 Hz; 17 people never seen in training).
Windows of 20 readings (1 s) -> features -> k-means symbols fitted on training people; pairs of neighbouring symbols per activity.
Movement-only features ("shape"): K=64 36% / 38% (20 / 60 s), K=256 36% / 40%; chance 5.6%. Orientation + movement ("both"): 25-30%.
Same symbols without order: 22% at K=64, 36% at K=256: order helps most when the alphabet is small (K=16: 20% vs 13%).
Hard activities are the eating ones (soup, chips, pasta, sandwich) that look alike on a wrist-less phone; not yet broken down.

**CMU benchmark** (DSL-StrongPasswordData, 51 people, 400 retypes of one password, train sessions 1-4, test 5-8, hold and
down-down times in 8 bands): 1 retype 74.9%, 3 retypes 87.3%, 5 retypes 90.0%, 10 retypes 93.2% (chance 2%). Without order
73.6 / 87.0 / 89.6 / 93.2%. As with KeyRecs, order adds almost nothing on a short fixed string.

**Parkinson's from free typing** (Tappy, 102 people with >=5,000 clean keystrokes: 76 Parkinson's, 26 not; 2.7 million
keystrokes; 5-fold by person, equal keystrokes per class, symbol = hand pair x hold band x gap band): no signal. Area under
the ROC curve 0.53 (pairs) and 0.54 (no order) with 6 bands and 2,000-keystroke streams; 0.50 / 0.51 with 3 bands, 5,000-keystroke
streams; 0.51 / 0.53 with 4 bands. Balanced accuracy 49-55%, i.e. chance. A web built from pooled people cannot find it:
differences between people are much bigger than the difference between the groups. Not a failure of the idea for the individual
(a person's own typing vs their earlier typing is the "who" test, which works), but the pooled-class version needs a
different design (e.g. each person's change over time, or features that cancel the person's baseline).

## Generic front end (10 Dec 2026, late)

vm/encode.py: three encoders (SymbolEncoder, BandEncoder, WindowEncoder), all fitted on training data only, plus `evaluate`
and `tune` (grid of settings scored on a validation part of the training data, best one refitted and used once on the test).
examples/generic_run.py runs the four data sets through it. Test numbers, chosen setting, hand-picked reference:

| data | chosen by the data | generic | hand-picked |
|---|---|---|---|
| malware, whole sample / 100 calls | all 314 calls | 43.3% / 39.4% | 43.8% / 37.4% |
| CMU typing, 1 / 5 retypes | 8 bands | 73.1% / 90.8% | 74.9% / 90.0% |
| KeyRecs typing, 1 / 5 retypes | 4 bands | 41.5% / 64.4% | 45.4% / 68.5% |
| WISDM activity, 20 / 60 windows | 40-reading windows, shape features, 64 clusters | 36.5% / 38.9% | 36.1% / 39.8% |

Within a couple of points everywhere. The one miss is KeyRecs: the validation (a person's later retypes, same session) cannot see
session-to-session drift, so it preferred fewer bands (54.1% vs 53.6% for 8, a tie); hand-picked 8 bands is 4 points better on
the next session. Validation should take the same kind of split as the test (a later session, unseen people). Window length
changes what "20 windows" means in seconds (40-reading windows = 40 s); a fixed duration would be fairer. tests/test_encode.py.

## Strangers on the other data (10 Dec 2026, 23:30)

vm/encode.strangers: classes dealt into groups; for each group S (strangers) a second group C is held out to set the
level (only 10% of C's streams may reach it, so the level never sees S); the encoder and webs use the remaining known classes only.
Two statistics: `best` (best per-pair score) and `margin` (best minus second best). Unseen people for WISDM; held-out
session for typing. Text reference (authors, 13-bit, stranger weight x6): 58% called, 100% right, 8.8% strangers claimed.

| data | statistic | known called | of those right | strangers claimed | ROC area |
|---|---|---|---|---|---|
| CMU typing (5 retypes, ~10 strangers per round) | margin | 66.5% | 99.5% | 14.8% | 0.853 |
| | best | 60.2% | 98.1% | 15.3% | 0.857 |
| KeyRecs typing (5 retypes, ~19 strangers per round) | margin | 48.9% | 94.7% | 13.3% | 0.724 |
| | best | 41.7% | 87.0% | 15.9% | 0.725 |
| Malware families (one stranger family per round) | best | 18.2% | 61.0% | 10.7% | 0.603 |
| WISDM activities (3 strangers per round, 60 windows) | margin | 23.5% | 76.6% | 19.4% | 0.502 |

Typing behaves like the authors: what it claims is right nearly every time, and about 85% of strangers are refused (set 10%,
reached 13-16% because the level is set on different people). Malware and activity cannot tell a stranger from a known class
(ROC 0.46-0.60): their recognition is already weak, and a new family/activity looks like the known ones.

## Two units and a bridge (10 Dec 2026, 23:35)

examples/bridge_wisdm.py. Unit A = phone accelerometer, unit B = phone gyroscope (same clock, starts aligned), each with its own
encoder (20-reading windows, movement-only, 64 shape-symbols). Per activity: A web, B web, and a bridge web of pairs (A at window t,
B at window t, or t+1). Unseen people, 60-window pieces, 6,080 of them (chance 5.6%).

| | same window | next window |
|---|---|---|
| A alone | 39.5% | 39.5% |
| B alone | 34.0% | 34.0% |
| A + B added | 40.2% | 40.2% |
| bridge alone | 37.5% | 39.4% |
| A + B + bridge | 39.7% | 40.2% |

The bridge adds nothing. Accelerometer and gyroscope both measure the same body movement, so the second unit is nearly redundant
(A + B only +0.7 over A) and the bridge has no new information to carry. This does not test the idea fairly: it needs units that see
DIFFERENT aspects (typing rhythm and word choice; calls and files touched), where the link between them is the new fact.

## Two units on the ten authors (10 Dec 2026, 23:55)

examples/two_units_text.py. 64 books, leave-one-book-out, 13-bit table. Unit A = word-pair web (as before). Unit B = sentence rhythm
(each sentence = length in 8 bands x ending . ? ! other; ordered pairs of successive sentences; never sees a word). Bridge = pairs
(word concept, length band of its sentence). Offsets cross-fitted. 1500-word streams / 600-word streams (chance 10%):

| | 1500 | 600 |
|---|---|---|
| A words | 87.7% | 82.2% |
| B sentence rhythm alone | 29.6% | 25.6% |
| bridge alone | 68.0% | 61.2% |
| A + B added | 87.4% | 82.2% |
| A + B + bridge (equal weight) | 84.4% | 79.4% |
| A + 0.5 (B + bridge) | 87.2% | 83.0% |
| A + 0.25 (B + bridge) | 88.1% | 83.9% |

B alone is weak (30%) but carries real, different information: Defoe 93%, Swift 67%, Chesterton 67%. Unit B adds nothing when simply
added to A. The bridge alone gets 68% from word x sentence-length, so it is not a copy of A, and at equal weight it moves
Defoe 82 -> 100 and Swift 86 -> 90 but costs Fielding 81 -> 52, Stevenson 75 -> 64, Dickens 75 -> 67. Equal weight overcounts (the bridge
re-uses the same words as A); down-weighted to 0.25 it gains 0.4 points at 1500 words and 1.7 at 600, a small gain and the weight
was chosen on the same books, so it is a sensitivity check, not a result. The gain is concentrated in authors with distinctive sentence
shape (Defoe), the loss in authors whose sentences look alike. Not yet a clear win; a weight chosen on held-out books is needed.

## Where this was left (10 Dec 2026, night) — to pick up in the morning

Design direction agreed with Alan:
- Stack, not side-by-side: unit 1 reads the data and outputs findings; unit 2's alphabet is unit 1's findings (a larger meta table), joined to a wider scope, building confidence in connections.
- The output is a PROFILE, not one number: finding, strength, runner-up and gap, coverage (share of the passage's pairs the web has seen), spread of evidence, consistency across successive passages, agreement between units, and the strongest contributing pairs. Usable standalone or fed to an AI as a weighting / associative memory.
- Next test: run unit 1 over successive passages of each held-out book (finding + profile per passage), build a small unit 2 on sequences of findings across the 64 books, and check (a) whether unit 2 corrects unit 1's wrong passages from their neighbours, (b) whether low coverage / small gap / disagreement between units predict unit 1's errors.
- Also open: weight for the second unit chosen on held-out books; strangers test on the final ten-author library; malware ceiling (labels or encoder); Parkinson's as a person's own change over time; fix typing validation to use a later session.

## Stacked units: profile and unit 2 (11 Dec 2026, morning)

examples/stacked_text.py. 64 books, 3,770 successive non-overlapping passages of 600 words (at most 60 per book), leave-one-book-out,
13-bit table. Unit 1 = word web; per passage a profile: finding, margin (best minus second, after offsets), coverage (share of the passage's
pairs the best author's web has seen), focus (share of the advantage from the strongest 10% of pairs). Unit 2 alphabet = (finding, margin band 1-3), web
per true author = successive-symbol pairs (+ each symbol with itself) from the findings of other books.

Unit 1 alone: 80.7% right per passage.

Does the profile predict the errors? Share right by third (lowest -> highest):
margin 58.3 / 88.8 / 94.9%; coverage 70.0 / 82.9 / 89.2%; focus 79.4 / 84.8 / 77.8% (no clear trend, dropped).
Both margin and coverage separate sound answers from shaky ones.

Windows of K passages from one book (non-overlapping):
| K | unit 1 alone | majority vote | sum of unit-1 scores | unit 2 on findings |
|---|---|---|---|---|
| 3 | 82.3% | 85.3% | 87.9% | 89.9% |
| 5 | 82.5% | 88.5% | 91.5% | 92.5% |
| 9 | 82.2% | 92.0% | 94.2% | 94.7% |

Correcting single passages from their neighbours (K passages centred on it): unit 1 wrong on 19.2% (K=5). Unit 2 fixes 444 and breaks 37
(net +407, 92.3% right after); majority vote fixes 373 and breaks 79 (net +294). K=9: unit 2 fixes 466 / breaks 27 (94.1% right after);
vote fixes 409 / breaks 58.

Reading: unit 2 beats the vote clearly (it knows the confidence and which authors get confused with which) and the plain sum of unit-1 scores
narrowly (+2.0 at K=3, +0.5 at K=9): most of the gain is simply continuity, the neighbours. Caveats: (1) assumes the neighbouring passages come
from one source; a stream that switches author would be dragged back toward the old one (not tested). (2) A training book's findings come from webs that saw
the held-out book (small leak). (3) Unit 2 is trained on only 64 books of findings.

## Source switches part-way (11 Dec 2026, late morning)

examples/switching_test.py. 300 streams: 12 passages (600 words) of a held-out book by author X, then 12 of a held-out book by author Y.
A reader sees passages one at a time and says who is writing NOW (past passages only). Unit-2 webs leave out both books. Unit A = word web
(80.7% per passage alone); unit B = sentence rhythm (16.4% per passage alone). Share right, by position:

| reader | before | lag 0 | lag 1 | lag 2 | lag 3 | lag 4 | lag 5+ | passages until right twice |
|---|---|---|---|---|---|---|---|---|
| unit 1 (one passage) | 79.2% | 80.3 | 76.7 | 74.3 | 80.7 | 76.3 | 79.8 | 1.8 |
| vote of last 5 | 87.3% | 1.3 | 7.7 | 63.7 | 82.7 | 86.3 | 87.0 | 3.2 |
| sum of last 5 | 88.9% | 6.0 | 29.0 | 61.0 | 82.7 | 90.3 | 89.8 | 2.6 |
| decay 0.6 (old evidence fades) | 88.1% | 29.7 | 66.0 | 77.3 | 86.7 | 85.0 | 88.2 | 1.9 |
| unit 2 on A's findings (last 5) | 90.2% | 3.3 | 21.7 | 68.0 | 88.0 | 90.7 | 90.2 | 2.7 |
| unit 2 on A + B findings (last 5) | 91.2% | 3.3 | 21.0 | 69.3 | 87.3 | 91.7 | 91.7 | 2.6 |

Reading: anything that pools passages clings to the old source for two to three passages after a switch (3-6% right at the switch point); unit 2
with a window of 5 is best when the source is steady (90-91%) and no faster than a plain sum at letting go. A decaying memory (old evidence fades) is
the best compromise: 88% when steady, 66% right one passage after the switch, settles in 1.9 passages. The second source (B, sentence rhythm) adds
about one point when steady (91.2 vs 90.2) and about 1.5 once settled; B alone is near chance per passage, so what it adds is association, not recognition. Not yet a
real gain. What is missing: a rule to drop the old context when a CONFIDENT new finding disagrees with it (reset on surprise), and a second source that is
more than a weak copy of the first.

## Wider table (kind of writing) and a reset rule (11 Dec 2026, midday)

examples/wider_table.py. 62 books (plays and poetry left out), 3,650 passages of 600 words. Unit G = five kind webs (novel, stories, essays+speeches,
travel, history+memoir), leave-one-book-out; unit 2 can see (author finding, kind finding) pairs of the same passage.

Kind recognition: 60.1% per passage (chance 20%). But the map of what kind each author's passages are taken for shows G has largely learned the AUTHOR: Austen 98% novel,
Swift 71% essays, Kipling 55% stories, Chesterton 56% stories, Defoe 62% novel / 35% essays (kinds with few authors: history = 3 books).

| K | unit 1 | sum of scores | unit 2 (A) | unit 2 (A+G) |
|---|---|---|---|---|
| 3 | 83.2% | 87.5% | 89.1% | 86.7% |
| 5 | 82.1% | 91.7% | 92.0% | 89.5% |
| 9 | 83.6% | 94.5% | 94.0% | 91.5% |

Correcting a passage from its 4 neighbours: unit 2 (A) fixes 403, breaks 51 (91.6% right after); unit 2 (A+G) fixes 382, breaks 105 (89.4%).
THE WIDER TABLE MADE IT WORSE by 2-3 points: the kind table brings no independent knowledge (it re-learns the author, noisily) and the cross pairs are sparse (62 books).

Reset rule (two successive confident findings naming the same new author drop the old context), 300 switching streams:
unit 2 (A): right one passage after the switch 17.3% -> 30.7% with reset; steady-state unchanged (91.3%); 73 resets after the switch, 5 false ones in 3,600 steady
positions. Decay reader: no change (it already forgets; 28 / 71 / 87% at lags 0 / 1 / 2). Unit 2 (A+G) + reset: 3.3 -> 29.3% at lag 1.
So reset is a cheap, safe improvement for the windowed reader (caught 73 of 300 switches immediately, 5 false alarms); it does not beat fading.

What the wider scope needs: a second table with knowledge that is independent of the first's classes - e.g. kinds learned from MANY authors per kind (not the same ten), or topic
tables - so its findings carry something the author table does not already have.

## A second table with independent knowledge: genres from modern books (11 Dec 2026, midday)

examples/genre_table.py. Table G = eleven genre webs from 330 modern books (Alan's Calibre tags; 30 per genre, 278 authors, first 50,000 words each), sharing nothing
with the ten classic authors but the concept table. Passages of 600 words; every held-out book scored by webs that never saw it (nor, for G, the same author).

Genre recognition on modern books (leave-one-book-out): 41.3% per passage (chance 9%). By genre: historical 75, ya 73, romance 60, western 49, stories 48, mystery 38, horror 34,
scifi 31, military 25, fantasy 13, fiction 9. The labels are Calibre tags, so noisy ("fiction" is mostly category romance; "historical" includes political non-fiction);
mix-ups: fiction -> romance, scifi / military / stories -> historical, horror / fantasy -> ya.

What G takes the classic authors for: almost all "historical" (Kipling 78%, Dickens 83%, Defoe 97%, Swift 99%, Fielding 99%, Austen 99%, Doyle 92%, Stevenson 93%,
Chesterton 86%, Twain 72%), a little "stories". G is acting as an ERA / style detector for the classics, not a genre recogniser; the modern books themselves spread across all genres.
Unit A (ten authors) is "confident" on 33% of classic passages but only 3% of modern ones.

Unit 2 with eleven classes (ten authors + MODERN), 5-passage windows, steady source:
| | classic books | modern books | balanced |
|---|---|---|---|
| unit 2 on A's findings | 90.9% | 57.5% | 74.2% |
| unit 2 on A + G findings | 91.6% | 81.3% | 86.4% |

Source switches (classic -> modern and modern -> classic, 400 streams): steady 72.8% -> 87.8%; right 2 passages after the switch 57.0% -> 63.0%, 4 passages after 71.0% -> 83.5%;
passages until right twice 3.8 -> 3.3; first two positions after the switch are still poor (3-6% and 21-23%: a window of 5 clings to the old source).

The independent table helps where the first one is blind: it tells "one of the ten" from "something else" (modern balanced +12 points) and leaves classic accuracy alone (+0.7).
The gain comes from G knowing about text A has never seen, which is the point of a wider scope, but it is measured against ONE kind of outsider (modern fiction), a very
different era. Not yet shown: that G helps with outsiders of the same era, or that its genre findings are useful in their own right (41%).

## Three tables: authors, classic-era kinds (Gutenberg), modern genres (11 Dec 2026, early afternoon)

examples/two_tables.py. Table A = ten classic authors; K = six kinds of writing from 347 Gutenberg books by 339 other authors (novel, stories, essays, travel, history,
memoir; from the fetch script, tagged by Gutenberg subject headings, so noisy: "memoir" includes novels with a biography heading); M = eleven modern genres (330 books, 278 authors).
Held out: all 64 classic books and every second outsider book; each scored by webs that never saw it (nor, for K and M, the same author). Unit 2 has twelve classes: ten authors,
GUT (a same-era outsider) and MOD (an other-era outsider).

Kind recognition on Gutenberg books: 46.2% per passage (chance 17%): essays 65, stories 63, history 57, travel 41, novel 35, memoir 16 (memoir -> history 197, novel -> stories 280).
K takes the classic authors for stories (Chesterton 60, Dickens 55, Kipling 46, Twain 44) or essays (Fielding 53, Swift 51): era/style, not clean kinds.

Steady source, 5 passages, share right:
| reader | classic | GUT (same era) | MOD (other era) | balanced |
|---|---|---|---|---|
| A | 88.7% | 25.3% | 54.4% | 56.1% |
| A + K | 84.5% | 33.5% | 63.9% | 60.6% |
| A + M | 88.5% | 25.3% | 77.9% | 63.9% |
| A + K + M | 85.1% | 26.1% | 80.8% | 64.0% |

Source switches (150 streams each): classic <-> MOD: steady 72.8% (A) -> 86.0% (A+M); passages until right twice 3.8 -> 3.3. classic <-> GUT: steady 62.7% (A) vs 67.7% (A+K),
61.6% (A+M); until right twice 6.1 / 5.8 / 5.3 / 5.7: no clear gain.

Reading: an independent table helps for an outsider of a DIFFERENT era (M: modern 54 -> 78%, classic untouched). For an outsider of the SAME era the gain is small and costs accuracy on the
real authors (K: GUT +8 points, classic -4). GUT is a catch-all of 339 authors with one or two books each, so "GUT" is not a tight class for unit 2 to learn; and K's own findings
are noisy (46%). So: the second table is only as useful as its labels and its separation from the first, and "something else of the same era" is not something a handful of
kind-tables can describe. Better routes: the confidence profile (low margin / low coverage = not one of mine), and more authors in the first table so that fewer outsiders are outsiders.

## Strangers test with real outsiders (ten authors vs 360 Gutenberg books and 330 modern books)

`examples/strangers_text.py`. Known = the 64 classic books of the ten authors, leave-one-book-out. Outsiders = 360 Gutenberg books (351 other authors, same era) and 330 modern books (278 authors), scored against the ten full webs. Claim level set on half the Gutenberg authors so about 10% of those are claimed, then applied to the other half and to all modern books. Output in `docs/other_data/strangers_text.txt`.

Single 600-word passages (known called / of those right / same-era strangers claimed / modern claimed / ROC same-era / ROC modern):
- best: 40.0% / 91.9% / 8.8% / 5.0% / 0.731 / 0.725
- margin: 38.7% / 94.7% / 8.3% / 3.7% / 0.721 / 0.755
- coverage: 23.8% / 90.5% / 9.2% / 3.7% / 0.664 / 0.725
- combined (margin + coverage): 40.2% / 93.6% / 8.4% / 3.1% / 0.743 / 0.797

Windows of 5 passages (3,000 words):
- best: 48.9% / 94.6% / 8.9% / 3.6% / 0.781 / 0.778
- margin: 50.3% / 96.6% / 8.5% / 1.7% / 0.794 / 0.844
- coverage: 29.7% / 96.9% / 11.8% / 2.8% / 0.686 / 0.776
- combined: 53.6% / 95.3% / 10.7% / 2.7% / 0.792 / 0.860

Reading: the profile route works. Holding the stranger claim rate to about 10%, the system still answers about half the known text at 95-97% right (the answers it does give are far better than the 87-92% it gets when forced to answer every passage). Modern outsiders are easier to refuse than same-era ones, as expected. Same-era strangers stay hard (ROC about 0.79): writers from the same period share enough word pairs that the margin alone cannot always tell "one of mine" from "like one of mine". Coverage alone is the weakest statistic; combined helps against modern text and margin is about as good against same-era text. A bigger author table is the obvious next lever.

## Reset rule on the twelve-class reader

`examples/two_tables.py` (Part 4 and new Part 5), output `docs/other_data/two_tables_reset.txt`. Rule: when two successive passages are both confident (top margin band) and name the same finding in a table, and that finding differs from the one the context was built on, drop the old context and restart from the last two passages. Checked on every table in the variant. 150 streams per switch type, 12 passages then the source changes.

- classic -> modern (another era), A+M: right one passage after the switch 20.7 -> 31.3%, two after 56.0 -> 60.7%, passages until right twice 3.3 -> 3.1; before the switch unchanged (86.0%); 44 resets after the switch, none before. A+K+M: 19.3 -> 30.0% and 52.0 -> 58.7%. A alone: nothing fires (the A table takes modern text for a classic author without a confident change).
- classic <-> Gutenberg (same era): gain is small (about +1 point at lag 1, no change after); the table cannot see the change, so the rule cannot either.
- Steady source: 0.00-0.05 false resets per stream, accuracy unchanged (A+M 61.8 vs 61.8%).

Reading: the rule is safe (almost no false resets) and helps exactly where a table can see the change of source, the first passage or two after it; where the tables cannot tell the sources apart it does nothing.

## Calibrated confidence profile (ten authors, real outsiders)

`vm/profile.py` (isotonic calibrator, four levels, `profile()` record), `examples/profile_text.py`, output `docs/other_data/profile_text.txt`, test `tests/test_profile.py`. Windows of 5 passages; score = margin + coverage (z); calibrator fitted on one half of the books/authors and tested on the other, folds swapped; known and stranger windows weighted equally (so a level answers: "if the system said this, how often was it a known author named right?"). Modern strangers were never in the calibration.

| level | windows | known and right | known but wrong | stranger | stated p |
|---|---|---|---|---|---|
| confident | 111 | 92.2% | 6.5% | 1.2% | 98% |
| likely | 347 | 85.8% | 3.3% | 10.8% | 81% |
| uncertain | 772 | 52.4% | 2.9% | 44.8% | 50% |
| not one of mine | 2,280 | 21.6% | 5.7% | 72.7% | 20% |

Where the strangers land: same-era 68% "not one of mine", 26% uncertain, 6% likely, 0% confident; modern 83% / 16% / 2% / 0%. Reliability by eighths of the stated range: stated and real are within a few points in all but two groups (stated 0.33, really 0.13; stated 0.15, really 0.27); mean gap 0.064. Stated confidence is a fair guide, a little rough at the low end.

## Broad table first, fine table loaded by the broad answer (ten authors, three branches)

`examples/hierarchy_text.py`, output `docs/other_data/hierarchy_text.txt`. Branches: EARLY (Defoe, Swift, Fielding, Austen), VICT (Dickens, Stevenson, Twain), LATE (Kipling, Doyle, Chesterton). Broad table = one web per branch. Readers: flat (ten authors), hard (best branch only), two (best two branches), feedback (if the fine answer is refused, load the next branch), feedback2 (same, but later branches must clear a higher level). Windows of 5 passages; claim level refuses the lowest 20% / 50% of known windows read in their own branch.

- Broad table: right branch first 87.9% (VICT only 73%), true branch within the best two 98.9% (single passages 82.4% / 97.0%).
- Forced answers: flat 90.7%, hard 82.9%, two branches 90.9%. Hard routing loses 8 points because of wrong routes; two branches loses nothing.
- Refuse lowest 50%: flat answers 50.0%, 95.5% right, 7.7% Gutenberg / 2.0% modern strangers claimed, 10 authors loaded; hard 48.9%, 93.5%, 9.9% / 2.5%, 3.3 loaded; two 39.7%, 94.0%, 6.7% / 1.4%, 6.4; feedback 52.1%, 91.0%, 14.7% / 9.0%, 6.6; feedback2 49.3%, 93.0%, 9.9% / 2.6%, 6.7.
- Refuse lowest 20%: flat 80.0% / 94.8% / 43.5% / 29.4%; hard 76.8% / 88.5% / 37.2% / 13.3%; feedback 86.4% / 83.6% / 55.6% / 47.5%; feedback2 77.3% / 88.6% / 37.4% / 13.6%.

Reading: on ten authors the hierarchy does not beat the flat table; hard routing keeps about 98% of the accuracy at the 50% claim level while loading a third of the authors (3.3 against 10). Feedback as first built is worse than no feedback: every extra branch tried is another chance to be wrongly accepted, so strangers get through (14.7% / 9.0%). Asking more of the later branches (feedback2) removes that and brings it level with hard routing, no better. The gain of this design is table size, and it should pay when the table holds hundreds of authors; the feedback only helps if the fine confidence is calibrated across the whole procedure rather than per branch.

## Hierarchy with the whole procedure calibrated

`examples/hierarchy_profile.py`, output `docs/other_data/hierarchy_profile.txt`. Each try of a branch (first, second, third in the broad ranking) has its own isotonic calibrator (fine score -> share right; known and stranger windows weighted equally; two folds). Feedback stops at the first try with p >= 0.70, otherwise answers with the best-p try.

At "likely" or better (p >= 0.70):
- flat: 46.1% of known windows answered, 95.4% right; strangers claimed 6.4% same-era, 1.5% modern; 10 authors loaded; stated-vs-real gap 0.064
- hard (first branch only): 38.0%, 95.8% right; strangers 3.8% / 1.3%; 3.2 authors loaded; gap 0.035
- feedback: identical answers to hard (38.0%, 95.8%, 3.8% / 1.3%); 9.3 authors loaded

Reading: with the procedure calibrated, feedback gives no recovery: a window sent to the wrong branch rarely reaches "likely" on its second or third try, so the loop mostly loads all three branches for nothing (9.3 against 3.2 authors) and ends with the same answers. Hard routing is better calibrated than the flat table (gap 0.035 against 0.064) and lets fewer strangers through (3.8% against 6.4% same-era) for the price of answering 8 points fewer known windows (38.0 against 46.1%) at the same 95-96% accuracy, with a third of the table loaded.

## Where this was left (11 Dec 2026)

Parked until more resources are available (the new machine and the large book drive, possibly the new year).

What stands:
- A single pair-web table with a calibrated confidence profile (`vm/profile.py`) is the core. On ten authors, windows of 3,000 words: at "likely" or better about half the known text is answered, 95-96% right, with a few percent of real outsiders wrongly claimed; stated confidence is within about 6 points of what actually happens.
- A second table helps only when it holds independent knowledge (another era, another source). Same-data second looks, hierarchy with hard routing, and the feedback loop added no accuracy at this size; hard routing saves about two thirds of the table loaded.
- The reset rule helps a passage or two after a source change where a table can see the change, and is safe in steady text.
- Generic front end (`vm/encode.py`) works on other data (typing, malware calls, activity), with the same pair-web engine.

To resume:
1. Large drive: a local table-building tool that walks folders and writes compact per-author / per-genre pair tables with one shared concept map (needs the top two folder levels and the file formats from the drive).
2. Re-run `profile_text`, `hierarchy_text` and `hierarchy_profile` on a table of hundreds of authors; this is where hierarchy and feedback should start to matter.
3. Parked: block-RAM table on Kintex, per-cell expiry, running the best table through the real CLI/card.
