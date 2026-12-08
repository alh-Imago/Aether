#!/bin/bash
# Build the 4 x 4 Aether board design for the Tang Nano 20K.
# Needs yosys, nextpnr-himbaechel-gowin (or yowasp-) and gowin_pack.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); OUT=$HERE/build
DEVICE="GW2AR-LV18QN88C8/I7"; TOP=aether_board
YS=$(command -v yosys || command -v yowasp-yosys) || { echo "yosys not found"; exit 1; }
PNR=$(command -v nextpnr-himbaechel || command -v nextpnr-himbaechel-gowin || command -v yowasp-nextpnr-himbaechel-gowin) \
  || { echo "nextpnr not found"; exit 1; }
PACK=$(command -v gowin_pack) || { echo "gowin_pack not found"; exit 1; }
mkdir -p "$OUT"; cd "$OUT"
rm -f $TOP.json ${TOP}_routed.json ${TOP}_report.json $TOP.fs
cp "$HERE/uart.v" "$HERE/aether_cell.v" "$HERE/$TOP.v" "$HERE/$TOP.cst" .
echo "== 1/3 synthesis =="
$YS -q -l board_synth.log -p "read_verilog -sv uart.v aether_cell.v $TOP.v; synth_gowin -nowidelut -top $TOP -json $TOP.json"
if grep -q "found logic loop" board_synth.log; then echo "combinational loop, see $OUT/board_synth.log"; exit 1; fi
echo "== 2/3 place and route =="
$PNR --device "$DEVICE" --vopt family=GW2A-18C --vopt cst=$TOP.cst --seed 1 --freq 27 \
  --json $TOP.json --write ${TOP}_routed.json --report ${TOP}_report.json > board_pnr.log 2>&1 \
  || { tail -20 board_pnr.log; exit 1; }
echo "== 3/3 pack =="
$PACK -d "$DEVICE" -o $TOP.fs -s $TOP.cst ${TOP}_routed.json
python3 - <<'PY'
import json
r = json.load(open("aether_board_report.json"))
for k in ("LUT4", "ALU", "DFF", "RAM16SDP4"):
    u = r["utilization"][k]
    print(f"{k:10} {u['used']:6} / {u['available']}")
for f in r["fmax"].values():
    print(f"Fmax {f['achieved']:.0f} MHz (needs {f['constraint']:.0f})")
PY
echo "Load (SRAM only):  openFPGALoader -b tangnano20k fpga/build/$TOP.fs"
