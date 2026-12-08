# Open items

Next
- [x] Run the 4 x 4 board design on the Tang (2026-12-08, all pass).
- [ ] `--size` option; build upwards to find the real limit (estimate: 8 x 8
      comfortable, 9 x 9 stretch).
- [x] Traffic test built and run in simulation (2026-12-08).
- [x] Run the traffic test on the board (2026-12-08, all delivered).
- [x] Visual front end (`vm/`, 2026-12-08).
- [x] Wait-for-partner rule in simulator and front end (2026-12-08).
- [ ] Wait-for-partner in the hardware cell; measure the LUT cost.
- [ ] Alan thinking about a FIFO for waiting arrivals (pipelining). Until then a
  second arrival from the same side replaces the first. Decide:
  (now: replaces it).
- [ ] Maybe: a fixed-side subtract, so "N minus W" can ignore arrival order.
- [ ] Send a front-end setup to the board and compare.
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
