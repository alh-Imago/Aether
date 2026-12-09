#!/bin/bash
# Build the 4 x 4 Aether board design for the Tang Nano 20K.
#   fpga/build_tang.sh         match cells (the first board design)
#   fpga/build_tang.sh pair    where-and-when cells (pairs, queues, turning)
#   WATCH=1 fpga/build_tang.sh pair   the same plus the scanner watchdog (aether_watch.v)
# Needs yosys, nextpnr-himbaechel-gowin (or yowasp-) and gowin_pack.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); OUT=$HERE/build
DEVICE="GW2AR-LV18QN88C8/I7"; TOP=aether_board
case "${1:-match}" in
  match) PAIR=0; NAME=aether_board ;;
  pair)  PAIR=1; NAME=aether_pair_board ;;
  *) echo "usage: $0 [match|pair]"; exit 1 ;;
esac
YS=$(command -v yosys || command -v yowasp-yosys) || { echo "yosys not found"; exit 1; }
PNR=$(command -v nextpnr-himbaechel || command -v nextpnr-himbaechel-gowin || command -v yowasp-nextpnr-himbaechel-gowin) \
  || { echo "nextpnr not found"; exit 1; }
PACK=$(command -v gowin_pack) || { echo "gowin_pack not found"; exit 1; }
mkdir -p "$OUT"; cd "$OUT"
rm -f $NAME.json ${NAME}_routed.json ${NAME}_report.json $NAME.fs
cp "$HERE/uart.v" "$HERE/aether_cell.v" "$HERE/aether_pair_cell.v" "$HERE/aether_watch.v" "$HERE/$TOP.v" "$HERE/$TOP.cst" .
echo "== 1/3 synthesis =="
$YS -q -l ${NAME}_synth.log -p "read_verilog -sv uart.v aether_cell.v aether_pair_cell.v aether_watch.v $TOP.v; chparam -set PAIR $PAIR -set WATCH ${WATCH:-0} $TOP; synth_gowin -nowidelut -top $TOP -json $NAME.json"
if grep -q "found logic loop" ${NAME}_synth.log; then echo "combinational loop, see $OUT/${NAME}_synth.log"; exit 1; fi
echo "== 2/3 place and route =="
$PNR --device "$DEVICE" --vopt family=GW2A-18C --vopt cst=$TOP.cst --seed 1 --freq 27 \
  --json $NAME.json --write ${NAME}_routed.json --report ${NAME}_report.json > ${NAME}_pnr.log 2>&1 \
  || { tail -20 ${NAME}_pnr.log; exit 1; }
echo "== 3/3 pack =="
$PACK -d "$DEVICE" -o $NAME.fs -s $TOP.cst ${NAME}_routed.json
python3 - "${NAME}_report.json" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
for k in ("LUT4", "ALU", "DFF", "RAM16SDP4"):
    u = r["utilization"][k]
    print(f"{k:10} {u['used']:6} / {u['available']}")
for f in r["fmax"].values():
    print(f"Fmax {f['achieved']:.0f} MHz (needs {f['constraint']:.0f})")
PY
echo "Load (SRAM only):  openFPGALoader -b tangnano20k fpga/build/$NAME.fs"
