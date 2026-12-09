# Six-book calibrated test through the real CLI.   TABLEOPTS="" | "--concepts" | "--vectors FILE"   LEN=200  STREAMS=60
# Each context is built from the first half of a book; calibration streams come from the next quarter,
# test streams from the last quarter (never text a context was built from).  Run from the repo root.
set -e
U=${U:-/mnt/user-data/uploads}; W=${W:-/tmp/books}; LEN=${LEN:-200}; N=${STREAMS:-60}
mkdir -p $W; cd $W; rm -f s.json table.json
C="python3 -m vm.cli --session s.json"
declare -A B=([Jungle]=4d7c7455 [Kim]=67902ddd [Copperfield]=6ce273bf [TwoCities]=5ecfd003 [Crusoe]=9cf9d055 [Moll]=c0b9161e)
for n in "${!B[@]}"; do
  f=$U/${B[$n]}-attachment.txt; L=$(wc -l < $f); head -n $((L/2)) $f > train_$n.txt
done
cat train_*.txt > all.txt
$C ingest all.txt --name table --out table.json --size 200 $TABLEOPTS > /dev/null
$C example "learning link" > /dev/null
for n in "${!B[@]}"; do $C ingest train_$n.txt --name $n --table table.json --store > /dev/null; done
first=$(printf '%s\n' "${!B[@]}" | sort | head -1)
for h in "0.5 0.75 cal" "0.75 1 test"; do set -- $h
  for n in "${!B[@]}"; do
    $C holdout $U/${B[$n]}-attachment.txt --truth $n --context $first --from $1 --to $2 --streams $N --length $LEN --out ${n}_$3.json > /dev/null
  done
done
$C calibrate $(for n in "${!B[@]}"; do echo ${n}_cal.json; done) --target 0.9 | tail -2
python3 - <<'PY'
import json, glob
from vm.session import Session
from vm import jobs
s = Session(); s.load(json.load(open("s.json")))
called = right = right_all = total = 0
for f in sorted(glob.glob("*_test.json")):
    j = json.load(open(f)); r = jobs.run_job(s, j)
    for st, src in zip(r["streams"], j["streams"]):
        total += 1; right_all += st["scores"][0][0] == src["truth"]
        if st["best"]: called += 1; right += st["best"] == src["truth"]
print(f"test streams: top score right {right_all} of {total}; clear best called {called}, right {right}")
PY
