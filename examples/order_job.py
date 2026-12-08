"""A-then-B against B-then-A.

Run from the repo root:  python3 -m examples.order_job
"""
from sim.jobs import shared_link, separate_links, run_order, cells_used

setups = [
    ("shared link, path history", shared_link("path")),
    ("shared link, no history", shared_link("none")),
    ("shared link, cell state only", shared_link("state")),
    ("separate links, no history", separate_links()),
]
for name, g in setups:
    ab = run_order(g, "AB")
    ticks = g.tick
    ba = run_order(g, "BA")
    verdict = "tells them apart" if ab != ba else "CANNOT tell"
    print(f"{name:30} AB {ab}  BA {ba}  cells {cells_used(g)}  "
          f"ticks {ticks}  {verdict}")
