# Aether as a side helper to an LLM

What the LLM's side sends, what comes back, and how the table that translates tokens into meanings is made.

## 1. The table: tokens to concepts
The cells work on 8-bit values, so a table holds at most 255 meanings, while a tokenizer has tens of thousands of
tokens. A context therefore maps many tokens onto one concept:

    python3 -m vm.cli ingest corpus.txt --name table --concepts --own 100 --clusters 98 --vocab 4000 --out table.json
    python3 -m vm.cli example "learning link" + ingest a.txt --name A --table table.json --store + ingest b.txt --name B --table table.json --store

- the `own` commonest words are concepts of their own (the small words that carry style and grammar);
- the next words down to `vocab` are grouped into `clusters` concepts by what stands just before and after them
  (k-means on neighbour counts, standard library only, a few seconds for a book-sized corpus), each named `~` and
  its commonest member;
- everything else goes to one catch-all concept `~other`, so no token is ever thrown away.
Contexts that are to be compared must share one table and one mapping (`--table table.json`).
The file is an `aether-context` of version 2 (see docs/formats.md): `names`, `web`, `aliases` (token to concept) and `other`.
A tokenizer's ids work as tokens: they are read as text, so the aliases are `{"1234": "~house", ...}`.
Making the table is host-side work (counting and clustering a corpus), not something the cells do; it is the
step that scales with the size of the corpus, and the part a bigger machine would speed up.

## 2. A job: a batch of streams and what to ask
    {"format": "aether-job", "version": 1, "id": "batch-17", "context": "A", "learn": false,
     "related": ["1234", "door"], "top": 8,
     "streams": [{"id": "s1", "tokens": [1234, 77, 9, "door"]}, ...]}
The reply gives, per stream: the context scores (adjusted by calibration), `best` when it is a clear best, the
pairs that met with the context's strength and lean, `unknown` tokens (none when the context has a catch-all) and
`to_other` (how many went to it), the watchdog flags, orphans and ticks. `related` adds, per token asked about, its
concept and the concepts the web has just after and just before it, strongest first: "what goes with this".
A job runs on the simulator or the card (`target card`), and a frozen job gives the same answer on both.

## 3. What a first measurement says
Three authors (Kipling, Dickens, Defoe), a context from one book each, 180 held-out streams of 200 words from a
second book each, through the cells, the same table size (about 200 concepts) both ways:

| table | top score right | tokens with no meaning |
|---|---|---|
| 200 commonest words, the rest dropped | 119 of 180 (66%) | 37% |
| 100 own + 98 clusters + catch-all | 127 of 180 (71%) | 0% |

Calibrated "clear best" was right on 80 of 94 calls (plain) and 76 of 91 (concepts). So mapping the whole vocabulary
costs nothing in how well contexts are told apart, gains a few points, and removes the dropped tokens, which is what
an LLM sending arbitrary tokens needs. Small samples (180 streams, three authors, one book each): treat the gain as
"not worse, probably a little better".

## 4. What is not there yet
- Tokens are matched as text; a real tokenizer's subword pieces would need its own aliases built from its corpus.
- Clusters come from co-occurrence of neighbours only, not from the LLM's own embeddings; a table built from those
  embeddings (cluster them to at most 255) is the obvious better source and fits the same file.
- Learning jobs run on the simulator only (the board does not report which pairs met).
- The web lives on the host; on the card only the cells and the links are. A table and web in block RAM on a larger
  card (Kintex) is the parked step that would let the host just stream data.
- The reply is JSON over files or the local server; a faster link and a streaming form are future work.
