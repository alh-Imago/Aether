# Three authors, several books each, through the real CLI with calibration; plus an anthology with ten writers no context knows.
#   TABLEOPTS="" | "--concepts" | "--vectors FILE"   LEN=200   STRANGERS=1 (calibrate with stranger streams too)
#   Run from the repo root.   Needs the Gutenberg texts (U below).
# Contexts: Kipling = Jungle, Just So, Puck;  Dickens = Copperfield, Great Expectations, Christmas Carol, Drood;
#           Defoe = Crusoe, Moll.   Held-out books: Kim, A Tale of Two Cities, Sheppard (first half calibrates, second half tests).
# Book 14 (The Great English Short-Story Writers): the Defoe and Dickens stories are extra tests of those contexts;
#   the other ten writers are not in any context (truth "none"): a clear best called for them is a false claim.
set -e
U=${U:-/mnt/user-data/uploads}; W=${W:-/tmp/authors}; LEN=${LEN:-200}
mkdir -p $W; cd $W; rm -f s.json table.json *.json
B14=$U/15304a71-Book_14.txt
C="python3 -m vm.cli --session s.json"
cat $U/4d7c7455-attachment.txt $U/19996278-Book_8.txt $U/8b629d7b-Book_9.txt > train_Kipling.txt
cat $U/6ce273bf-attachment.txt $U/acc1818e-Book_11.txt $U/15e2b087-Book_12.txt $U/757c66db-Book_13.txt > train_Dickens.txt
cat $U/9cf9d055-attachment.txt $U/c0b9161e-attachment.txt > train_Defoe.txt
cat train_*.txt > all.txt
$C ingest all.txt --name table --out table.json --size 200 $TABLEOPTS > /dev/null
$C example "learning link" > /dev/null
for a in Kipling Dickens Defoe; do $C ingest train_$a.txt --name $a --table table.json --store > /dev/null; done
declare -A HELD=([Kipling]=$U/8efbd340-Book_7.txt [Dickens]=$U/a3ab8920-Book_10.txt [Defoe]=$U/fa609737-Book_15.txt)
for a in Kipling Dickens Defoe; do
  $C holdout ${HELD[$a]} --truth $a --context Kipling --from 0 --to 0.5 --streams 60 --length $LEN --out cal_$a.json > /dev/null
  $C holdout ${HELD[$a]} --truth $a --context Kipling --from 0.5 --to 1 --streams 100 --length $LEN --out test_$a.json > /dev/null
done
story() { sed -n "$2,$3p" $B14 > story_$1.txt; }       # name first-line last-line
story DefoeVeal 1023 1343;  story DickensBoots 4057 4503
story Hogg 1344 1943; story Irving 1944 2436; story Hawthorne 2437 2829; story Poe 2830 3544; story Brown 3545 4056
story Stockton 4504 4844; story Twain 4845 5240; story Harte 5241 5669; story Hardy 5670 6635; story James 6636 8010
story Stevenson 8011 8831
$C holdout story_DefoeVeal.txt --truth Defoe --context Kipling --streams 30 --length $LEN --out in_Defoe.json > /dev/null
$C holdout story_DickensBoots.txt --truth Dickens --context Kipling --streams 30 --length $LEN --out in_Dickens.json > /dev/null
for w in Hogg Irving Hawthorne Poe Brown Stockton Twain Harte Hardy James Stevenson; do
  $C holdout story_$w.txt --truth none --context Kipling --from 0 --to 0.5 --streams 15 --length $LEN --out cal_out_$w.json > /dev/null
  $C holdout story_$w.txt --truth none --context Kipling --from 0.5 --to 1 --streams 30 --length $LEN --out out_$w.json > /dev/null
done
CAL="cal_Kipling.json cal_Dickens.json cal_Defoe.json"
if [ -n "$STRANGERS" ]; then CAL="$CAL $(ls cal_out_*.json)"; fi
$C calibrate $CAL --target 0.9 | tail -4
python3 - <<'PY'
import json, glob, collections
from vm.session import Session
from vm import jobs
s = Session(); s.load(json.load(open("s.json")))
def run(files):
    rows = []
    for f in files:
        j = json.load(open(f)); r = jobs.run_job(s, j)
        for st, src in zip(r["streams"], j["streams"]):
            rows.append((src["truth"], st["scores"][0][0], st["best"]))
    return rows
def report(title, files, inset=True):
    rows = run(files); n = len(rows)
    called = [r for r in rows if r[2]]
    if inset:
        print(f"{title}: top score right {sum(r[0]==r[1] for r in rows)} of {n}; clear best called {len(called)}, right {sum(r[0]==r[2] for r in called)}")
    else:
        print(f"{title}: {n} streams from writers no context knows; clear best claimed for {len(called)} ({len(called)/n:.0%})")
        who = collections.Counter(r[1] for r in rows); print("   top score goes to:", dict(who))
report("held-out books (Kim, Two Cities, Sheppard)", sorted(glob.glob("test_*.json")))
conf = collections.Counter((r[0], r[1]) for r in run(sorted(glob.glob("test_*.json"))))
print("   per author (true -> top score):", {t: {p: conf[(t, p)] for p in ("Kipling", "Dickens", "Defoe") if conf[(t, p)]} for t in ("Kipling", "Dickens", "Defoe")})
report("Book 14 Defoe and Dickens stories", sorted(glob.glob("in_*.json")))
for f in sorted(glob.glob("out_*.json")):
    pass
report("Book 14, other ten writers + Stevenson", sorted(glob.glob("out_*.json")), inset=False)
PY
