# Moving to the Kintex: what S-Core already provides

Read on 2026-12-09 from Imago-Unicell branch `S-Core_go`, folder `s-core/`
(commit 88c3bbb). Nothing here has been built or run for Aether yet.

Card: YPCB-00338-1P1, XC7K480T-FFG1156, 298,600 LUTs. No serial port; the PC
link is JTAG. Clock on pin AA28, 50 MHz.

## Reuse

- `fpga/jtag_link_v2.v` (121 lines): a byte link through JTAG user register 1.
  Its design side is rb_data / rb_valid and tb_data / tb_send / tb_busy, the
  same shape `aether_board` takes from `uart.v`. It needs a BSCANE2 instance
  (see `fpga/sc_top_k7_v15.v`) and a system clock at least 4 x the JTAG clock.
  Bytes arrive one per RXGAP clocks.
- `jtagport.py`, `_v2`, `_v3`: host side, via OpenOCD, with write() and read(n),
  so it can stand where `SerialLink` is. Its read has no per-call timeout
  argument, which `host/traffic.py` uses.
- `k7/openocd_ft232h.cfg`, `k7/sc_k7_v1.xdc` (clock and LED pins).
- Block RAM: `fpga/farram_bram_v2.v` keeps two separate banks, because one large
  array failed a Vivado design rule (REQP-1962).

## Warnings recorded there (`K7_BUILDS_AND_LOADING_v1.md`)

- Open tools and Vivado builds are separate lines. A design with falling-edge
  registers before block RAM worked in one and failed in the other.
- Load to SRAM only. The nix-store openFPGALoader works; the system one fails.
- Never load a bitstream whose timing failed.

## Steps, when wanted

1. A Kintex top: `aether_board` with the UART swapped for the JTAG link.
2. Simulate it with the existing board jobs, then build 4 x 4 and run them.
3. Make the grid size a parameter all the way through (cell number is one byte,
   so up to 256 cells without a protocol change), then grow it.
4. Only then block RAM: queued input data and captured outputs at the edges,
   since the JTAG link will be the bottleneck.

Aether's cells keep rules and links in LUT RAM, so the room is set by LUTs. The
Tang build uses about 700 LUT4 per cell including the board logic; Kintex LUT6
counts will differ and need a real build.
