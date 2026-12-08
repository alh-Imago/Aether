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
