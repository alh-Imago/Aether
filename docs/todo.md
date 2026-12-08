# Open items

Next
- [x] Run the 4 x 4 board design on the Tang (2026-12-08, all pass).
- [ ] `--size` option; build upwards to find the real limit (estimate: 8 x 8
      comfortable, 9 x 9 stretch).
- [ ] Traffic test: how long packets wait at a busy join, shared link against
      separate links.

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
