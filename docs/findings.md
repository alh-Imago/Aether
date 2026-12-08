# Findings

## 2026-12-08, simulator option A

- **Route:** with path history, a cell can treat the same value differently
  according to how it reached the previous cell. Without it, or with only the
  cell's own last arrival port, that cell cannot. This is true by design, so it
  checks the simulator rather than showing an advantage.
- **Order:** path history on its own cannot tell A-then-B from B-then-A when A
  and B are separate packets, because nothing in the cell changes. Plain cell
  state can. The order job in the first experiment therefore needs the cell to
  hold something (option B or C).
- A history field with four ports plus "none" fits in 3 bits. Eight ports plus
  "none" needs 4.
- Not modelled: serial timing, backpressure.

## 2026-12-08, held byte (option B)

Order job: A and B send the same value; one cell must answer differently for
A-then-B and B-then-A. See `sim/jobs.py`, run `python3 -m examples.order_job`.

- A and B on a shared link: succeeds with path history plus a held byte. Fails
  with no history, and with the cell remembering its own last arrival port.
- Without history it also succeeds if B's traffic takes a separate route to a
  different port. In this layout that costs 2 more cells and a longer path.
- So the gain shown so far is that path history lets two flows share a link
  and stay distinct. It is not something impossible without it.
- Cost not yet counted: the history bits on every link and in every rule
  lookup. Needs LUT figures from an FPGA build to compare fairly.
- Only one step: if one more shared cell sits between B and C, the difference
  is lost before it reaches C.
