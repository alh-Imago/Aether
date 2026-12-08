#!/bin/bash
# LUT cost of the history, Tang Nano 20K, open flow (same as the S-Core builds).
# Needs yosys and nextpnr-himbaechel-gowin (or the yowasp- versions).
# Usage: fpga/cost_tang.sh [--synth-only] [--size N]    (N x N grid, default 3)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); OUT=$HERE/build
DEVICE="GW2AR-LV18QN88C8/I7"; SYNTH_ONLY=0; SIZE=3
while [ $# -gt 0 ]; do case "$1" in
  --synth-only) SYNTH_ONLY=1; shift;; --size) SIZE=$2; shift 2;;
  *) echo "unknown option $1"; exit 1;; esac; done
YS=$(command -v yosys || command -v yowasp-yosys) || { echo "yosys not found"; exit 1; }
PNR=""
if [ $SYNTH_ONLY = 0 ]; then
  PNR=$(command -v nextpnr-himbaechel || command -v nextpnr-himbaechel-gowin || command -v yowasp-nextpnr-himbaechel-gowin) \
    || { echo "nextpnr not found (use --synth-only)"; exit 1; }
fi
mkdir -p "$OUT"; cd "$OUT"
rm -f report?.json cell?.json grid?.json
cp "$HERE/aether_cell.v" "$HERE/aether_grid.v" .
printf 'IO_LOC "clk" 4;\nIO_LOC "si" 70;\nIO_LOC "led" 15;\n' > grid.cst

for H in 0 1 2; do
  $YS -q -l cell$H.log -p "read_verilog -sv aether_cell.v; chparam -set HIST $H aether_cell; synth_gowin -nowidelut -top aether_cell -json cell$H.json"
  if [ $SYNTH_ONLY = 0 ]; then
    echo "building ${SIZE}x${SIZE} grid, HIST=$H ..."
    $YS -q -l grid$H.log -p "read_verilog -sv aether_cell.v aether_grid.v; chparam -set HIST $H -set W $SIZE -set H $SIZE aether_grid; synth_gowin -nowidelut -top aether_grid -json grid$H.json"
    if grep -q "found logic loop" grid$H.log; then echo "combinational loop, see $OUT/grid$H.log"; exit 1; fi
    $PNR --device "$DEVICE" --vopt family=GW2A-18C --vopt cst=grid.cst --seed 1 --freq 27 \
      --timing-allow-fail --json grid$H.json --report report$H.json > pnr$H.log 2>&1 \
      || { echo "place and route failed for HIST=$H, see $OUT/pnr$H.log"; rm -f report$H.json; }
  fi
done
python3 "$HERE/cost_report.py" "$OUT" "$SIZE" "$SYNTH_ONLY"
