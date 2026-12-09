# What Hex-N's neural bus design offers the web of meanings

Read on 2026-12-09 from the Hex-N branch of Imago-Unicell:
`docs/hex-n/HEXN_NEURAL_BUS_DESIGN_v1.md` and `MODEL_3_NEURAL_BUS_v1.md`.
Everything about Hex-N below is as that branch records it (mostly [sim] and
[rtl]; nothing about it was re-run here). The Aether side is the simulator only.

## Where the two designs differ

Hex-N's network: cells on shared buses, a weight per source number, an
accumulator that leaks and fires at the cell's own threshold, and a **map** (the
set of cells that fired in a run) that a matcher compares with stored maps. The
PC does all the training; the chip only holds numbers and counts fires.

Aether: cells on a grid with one-step history, links of strength and lean per
(side, history) entry, and now a web of meanings kept by name. There is no
accumulator and no firing threshold; a link steers once its strength reaches
"steers at".

## What carries over (taken or proposed)

1. **Seed from a trusted library, bound live drift.** Hex-N lets weights move
   only within a ceiling of the starting wiring, and promotes only after
   confirmed hits. Taken: the web's *seed cap* (a seeded link may start with at
   most N strength, so it cannot steer until real use adds to it) and the
   *web fade*. Together they answer the risk that a table swap leaves a cell
   confidently wrong: tested with names kept and numbers swapped, the lean
   corrects one contrary use at a time (tests/test_link.py).
2. **Prune by size.** Hex-N trains dense and keeps the largest weights (42% of
   the links kept 95/90/75/44 recall against 97/95/87/55 dense). The web could
   be pruned the same way when it is full: drop the weakest entries, not the
   oldest. Not built; the web has no size limit yet.
3. **Self-set thresholds.** Each Hex-N cell nudges its threshold toward a target
   firing rate, which removed most dependence on the starting value. The Aether
   equivalent would be each cell adjusting its own "steers at" by how often its
   links turn traffic. Not built; today "steers at" is one setting per rule.
4. **Stored maps and a matcher.** A map is the set of cells that fired. The
   Aether version would be the set of web links used in a run, kept as a named
   *context*, with a matcher saying which stored context the live traffic is
   nearest to (overlap, shared over union, no division, as in Hex-N). That would
   let the system pick the right table by itself rather than being told. Not
   built; this is the most promising part and the one that fits "change the
   context by changing the table".

## What does not carry over, and the warning

- Hex-N's own results: depth did not help (each layer carried less than the
  one before), competition between cells made recall worse, and on real speech
  the network was at chance (10 to 19% against 10% chance) while a plain
  template reached 69 to 86%. It was parked on 11 Nov unless a new application
  turned up. It was also never compared with a plain lookup of the same test
  patterns.
- So the same question applies to the web: does it beat a plain table of
  pair counts? The web *is* close to a table of pair counts. What it adds is
  that cells use it to steer; that needs a test where steering by the web gives
  a different, better routing than the same cells without it.
- A shared bus carries one packet per clock; Aether's cells work in parallel
  per side. The bus structure itself is not a fit, only the training ideas.

## Suggested order

1. A test where the web visibly changes where traffic goes (two contexts, same
   cells, table swapped, web carried over).
2. Stored contexts and the overlap matcher (item 4).
3. Web pruning by strength with a size limit (item 2).
4. Self-set "steers at" (item 3), last, since Hex-N's own gain from it was
   about stability and not accuracy.
