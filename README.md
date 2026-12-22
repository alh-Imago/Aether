# Aether

An experiment in event-driven computing: cells with local state, no central
dispatcher, where the path data has taken can influence the result.

**Status (2026-12-08):** simulator with options A (the history picks which
stored rule runs) and B (each cell holds one byte). A Verilog cell exists for
costing on the Tang Nano 20K, and a 4 x 4 board design with a UART loader that
has run on a real board (2026-12-08): all five order-job layouts matched the
simulator.

## Layout and use

| Folder | Holds |
|---|---|
| `sim/` | the simulator |
| `tests/` | all tests |
| `examples/` | small runnable demonstrations |
| `fpga/` | Verilog cell, board design and Tang builds |
| `host/` | PC side: loads jobs and compares with the simulator |
| `vm/` | visual front end |
| `docs/` | notes and findings |

From the repo root (Python 3, nothing to install):

    python3 -m unittest discover -s tests
    python3 -m examples.two_routes
    python3 -m examples.order_job
    python3 -m examples.longer_reach
    fpga/cost_tang.sh

The Verilog tests need `iverilog`; the cost build needs `yosys` and
`nextpnr-himbaechel-gowin` (or the `yowasp-` versions).

## Visual front end (no board needed)

    python3 -m vm.server

Opens a page in the browser: the grid, an input and output window at every edge,
rule setting for a cell, row, column or the whole grid, step and play, save and
open. It runs the Python simulator, one hop per tick; it does not model the
board's clock timing. Local machine only. Ctrl-C stops it.

## Where-and-when cells on the board, with weighted links

    fpga/build_tang.sh pair
    openFPGALoader -b tangnano20k fpga/build/aether_pair_board.fs
    python3 -m host.pairs

`host.pairs` runs the examples on the board and compares them with the
simulator, including the strength, lean and fade count of every link, then
measures the speed of one cell. To run a setup saved from the
front end (4 x 4):

    python3 -m host.pairs --setup aether_setup.json --send N1=10 W1=4

Differences from the front end: queues are 8 deep, and a full queue makes the
sender wait instead of dropping. A setup where two sides share a partner but do
not pair with each other is refused. Loading rules into the board starts every
link fresh, even if the saved setup had learned something. A cell with a fading
link takes nothing for 20 clocks after each firing.

## Run it on a Tang Nano 20K

    fpga/build_tang.sh
    openFPGALoader -b tangnano20k fpga/build/aether_board.fs
    sleep 3
    python3 -m host.aether_host
    python3 -m host.traffic

The load is to SRAM, so it is gone after a power cycle.

## Idea

Cells act when information arrives. Each holds local state and can do four
jobs: event detection, state, transformation and routing.

The addition to test first: persistence comes from the history of the data's
path, even one step back, rather than a spiking neural design. Data plus its
path influences the result, and so the cell itself.

The starting proposal came out of a conversation with an AI system
(ChatGPT). "Aether" is a provisional name.

## Rules

- No hidden central coordinator.
- Deterministic replay: every event and state change can be examined.

## First experiment

1. Simulate a 4 x 4 grid with dedicated links between neighbours.
2. Run it with path history on and off, on a job where order matters
   (A then B against B then A).
3. Give the history-off version the same extra bits as ordinary state.
4. Define what happens when two packets arrive on the same clock.

**Question to answer:** what can path history do that plain cell state can't?

## Open

- 4-way or 8-way links.
- Serial links between cells: framing and "not ready" signalling.
- What a cell does with the history beyond option A (see `docs/findings.md`).
- Competing interpretations (a later stage) have no mechanism yet.

## Related work and caution

Event-driven computing is well established (dataflow machines, asynchronous
logic, neuromorphic chips). No novelty is claimed. The idea is close to the
two-arrival firing model in Imago UniCell, with some overlap with Hex-N.

Applications of the Imago systems on FPGA hardware, one folder per design, are kept in a separate repository: [alh-Imago/Imago-FPGA-Explorations](https://github.com/alh-Imago/Imago-FPGA-Explorations).

## Licence

Software: MIT (`LICENSE`). Hardware: CERN-OHL-P v2 (`LICENSE-HARDWARE`).
See `NOTICE`.
