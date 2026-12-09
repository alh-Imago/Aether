"""What changes when a full queue makes the sender wait instead of dropping?

Run from the repo root:  python3 -m examples.full_queue

1. Every job the board is tested with, run in both modes: do any results differ?
2. Overload: more values arrive on one side than the queue holds, before any
   partner shows up. Drop loses the extra ones; wait holds them until a partner
   frees a place, so nothing is lost and the order is kept.
"""
from host import pairs
from vm.examples import EXAMPLES
from vm.session import Session


def run_job(example, text, when_full):
    s = Session()
    s.load(EXAMPLES[example])
    s.resize(s.grid.width, s.grid.height, s.grid.mode, when_full=when_full)
    for name, value in pairs.parse_sends(text):
        s.queue(name, [value])
        s.run()
    return s.state()["outputs"], s.grid.lost


def jobs():
    same = 0
    for label, example, text in pairs.JOBS:
        a, b = run_job(example, text, "drop"), run_job(example, text, "wait")
        if a == b:
            same += 1
        else:
            print("DIFFERENT:", label, a, b)
    print(f"{same} of {len(pairs.JOBS)} board jobs give identical outputs and losses in both modes")


def overload(depth=8, values=12):
    print(f"\noverload: {values} values arrive on N before any partner, queue depth {depth}")
    for mode in ("drop", "wait"):
        s = Session()
        s.load(EXAMPLES["pipeline queue"])
        s.resize(4, 4, "path", depth=depth, when_full=mode)
        s.queue("N1", list(range(1, values + 1)))
        s.run()
        first = s.state()
        s.queue("W1", [1] * values)
        s.run()
        last = s.state()
        out = [o[1] for o in last["outputs"].get("E1", [])]
        print(f"  {mode:>4}: after the N values: lost {first['lost']}, stalled {first['stalled']}; "
              f"after the partners: lost {last['lost']}, {len(out)} results {out}")


if __name__ == "__main__":
    jobs()
    overload()
