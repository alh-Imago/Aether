# "None of these": three authors plus strangers, four ways of handling strangers.   Run from the repo root.
#   TABLEOPTS="" | "--concepts" | "--vectors FILE"   LEN=200   W=workdir
#   NONECTX=1   a stored context "none", built from seven unrelated writers (NLTK's Gutenberg corpus: Austen, Chesterton,
#               Edgeworth, Melville, Carroll, Bryant, Burgess; about 40,000 words each, N=dir), so a clear best of
#               "none" is the answer "none of these"
#   SOFF=1      calibrate with --stranger-offsets (strangers count as a class when each context's bias is measured)
#   FLOOR=1     calibrate with --floor (a minimum winning score as well as a minimum lead)
# Always: calibration uses stranger streams from the first half of each of the eleven other Book 14 writers; the test
# uses their second halves (330 streams) and, separately, Grace Aguilar's two volumes (200 streams, test only).
set -e
U=${U:-/mnt/user-data/uploads}; W=${W:-/tmp/none}; LEN=${LEN:-200}; N=${N:-/tmp/nltk/gutenberg}
mkdir -p $W; cd $W; rm -f s.json table.json *.json
B14=$U/15304a71-Book_14.txt
C="python3 -m vm.cli --session s.json"
cat $U/4d7c7455-attachment.txt $U/19996278-Book_8.txt $U/8b629d7b-Book_9.txt > train_Kipling.txt
cat $U/6ce273bf-attachment.txt $U/acc1818e-Book_11.txt $U/15e2b087-Book_12.txt $U/757c66db-Book_13.txt > train_Dickens.txt
cat $U/9cf9d055-attachment.txt $U/c0b9161e-attachment.txt > train_Defoe.txt
cat train_Kipling.txt train_Dickens.txt train_Defoe.txt > all.txt
$C ingest all.txt --name table --out table.json --size 200 $TABLEOPTS > /dev/null
$C example "learning link" > /dev/null
for a in Kipling Dickens Defoe; do $C ingest train_$a.txt --name $a --table table.json --store > /dev/null; done
story() { sed -n "$2,$3p" $B14 > story_$1.txt; }
story DefoeVeal 1023 1343;  story DickensBoots 4057 4503
story Hogg 1344 1943; story Irving 1944 2436; story Hawthorne 2437 2829; story Poe 2830 3544; story Brown 3545 4056
story Stockton 4504 4844; story Twain 4845 5240; story Harte 5241 5669; story Hardy 5670 6635; story James 6636 8010
story Stevenson 8011 8831
if [ -n "$NONECTX" ]; then
  : > train_none.txt
  for f in austen-emma chesterton-ball edgeworth-parents melville-moby_dick carroll-alice bryant-stories burgess-busterbrown; do
    head -c 230000 $N/$f.txt >> train_none.txt; echo >> train_none.txt
  done
  $C ingest train_none.txt --name none --table table.json --store > /dev/null
fi
declare -A HELD=([Kipling]=$U/8efbd340-Book_7.txt [Dickens]=$U/a3ab8920-Book_10.txt [Defoe]=$U/fa609737-Book_15.txt)
for a in Kipling Dickens Defoe; do
  $C holdout ${HELD[$a]} --truth $a --context Kipling --from 0 --to 0.5 --streams 60 --length $LEN --out cal_$a.json > /dev/null
  $C holdout ${HELD[$a]} --truth $a --context Kipling --from 0.5 --to 1 --streams 100 --length $LEN --out test_$a.json > /dev/null
done
for w in Hogg Irving Hawthorne Poe Brown Stockton Twain Harte Hardy James Stevenson; do
  $C holdout story_$w.txt --truth none --context Kipling --from 0 --to 0.5 --streams 15 --length $LEN --out cal_out_$w.json > /dev/null
  $C holdout story_$w.txt --truth none --context Kipling --from 0.5 --to 1 --streams 30 --length $LEN --out out_$w.json > /dev/null
done
$C holdout $U/6598e24c-attachment.txt --truth none --context Kipling --streams 100 --length $LEN --out aguilar1.json > /dev/null
$C holdout $U/86233d93-attachment.txt --truth none --context Kipling --streams 100 --length $LEN --out aguilar2.json > /dev/null
$C holdout story_DefoeVeal.txt --truth Defoe --context Kipling --streams 30 --length $LEN --out in_Defoe.json > /dev/null
$C holdout story_DickensBoots.txt --truth Dickens --context Kipling --streams 30 --length $LEN --out in_Dickens.json > /dev/null
$C calibrate cal_Kipling.json cal_Dickens.json cal_Defoe.json cal_out_*.json --target 0.9 ${SOFF:+--stranger-offsets} ${FLOOR:+--floor} | tail -4 | grep -v "keep calibration"
python3 - <<'PY'
import json, glob, collections
from vm.session import Session
from vm import jobs
s = Session(); s.load(json.load(open("s.json")))
AUTH = ("Kipling", "Dickens", "Defoe")
def run(files):
    rows = []
    for f in files:
        j = json.load(open(f)); r = jobs.run_job(s, j)
        for st, src in zip(r["streams"], j["streams"]):
            rows.append((src["truth"], st["scores"][0][0], st["best"]))
    return rows
def inset(title, files):
    rows = run(files); n = len(rows)
    claimed = [r for r in rows if r[2] in AUTH]
    print(f"{title}: top right {sum(r[0]==r[1] for r in rows)} of {n}; clear best for an author {len(claimed)}, right {sum(r[0]==r[2] for r in claimed)}"
          + (f"; clear best 'none' (wrong) {sum(r[2]=='none' for r in rows)}" if "none" in s.contexts else ""))
def strangers(title, files):
    rows = run(files); n = len(rows)
    claimed = sum(r[2] in AUTH for r in rows)
    out = f"{title}: {n} streams; clear best names an author for {claimed} ({claimed/n:.0%})"
    if "none" in s.contexts:
        out += f"; says 'none of these' for {sum(r[2]=='none' for r in rows)}; top score 'none' for {sum(r[1]=='none' for r in rows)}"
    else:
        out += f"; top score to {dict(collections.Counter(r[1] for r in rows))}"
    print(out)
inset("held-out books", sorted(glob.glob("test_*.json")))
inset("Book 14 Defoe+Dickens stories", sorted(glob.glob("in_*.json")))
strangers("unseen writers (Book 14)", sorted(glob.glob("out_*.json")))
strangers("Aguilar (two volumes)", ["aguilar1.json", "aguilar2.json"])
PY
