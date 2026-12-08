"""Print the table for cost_tang.sh."""
import json
import sys
from pathlib import Path

out, size, synth_only = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3] == "1"
NAMES = {0: "no history", 1: "history, full table", 2: "history, match"}


def counts(path):
    modules = json.loads(path.read_text())["modules"]
    top = next(m for n, m in modules.items()
               if int(str(m.get("attributes", {}).get("top", "0")), 2))
    c = {"LUT": 0, "ALU": 0, "FF": 0, "RAM16": 0}
    for cell in top["cells"].values():
        t = cell["type"]
        if t.startswith("LUT"):
            c["LUT"] += 1
        elif t == "ALU":
            c["ALU"] += 1
        elif t.startswith("DFF"):
            c["FF"] += 1
        elif t.startswith("RAM16"):
            c["RAM16"] += 1
    return c


print("\nOne cell, synthesis only")
print(f"  {'':22}{'LUT':>6}{'ALU':>6}{'FF':>6}{'RAM16':>7}")
for h, name in NAMES.items():
    c = counts(out / f"cell{h}.json")
    print(f"  {name:22}{c['LUT']:6}{c['ALU']:6}{c['FF']:6}{c['RAM16']:7}")

if not synth_only:
    print(f"\n{size}x{size} grid after place and route (harness included)")
    for h, name in NAMES.items():
        report = out / f"report{h}.json"
        if not report.exists():
            print(f"  {name:22}did not place and route")
            continue
        r = json.loads(report.read_text())
        u = r["utilization"]
        used = "  ".join(f"{k} {u[k]['used']}/{u[k]['available']}"
                         for k in ("LUT4", "ALU", "DFF", "RAM16SDP4") if k in u)
        fmax = min((f["achieved"] for f in r["fmax"].values()), default=0)
        print(f"  {name:22}{used}  Fmax {fmax:.0f} MHz")
